import json
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "collector" / "src"))

from scoring import (  # noqa: E402
    apply_hysteresis,
    classify_exploit_vectors,
    score_snapshot,
)
from solana_rpc import compute_stable_pair_dominance_pct  # noqa: E402
from collect import _compute_metrics  # noqa: E402


NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def healthy_inputs(**overrides):
    values = {
        "captured_at": NOW,
        "dex_price_usd": 1.0,
        "worst_pool_dominance_pct": 50.0,
        "pool_observations": [
            {
                "pool_id": 1,
                "dominance_pct": 50.0,
                "liquidity_usd": 1_000_000,
                "stable_pair_eligible": True,
            },
            {
                "pool_id": 2,
                "dominance_pct": 45.0,
                "liquidity_usd": 500_000,
                "stable_pair_eligible": True,
            },
        ],
        "liquidity_24h_change_pct": None,
        "dex_oracle_spread_pct": None,
        "oracle_age_sec": None,
        "oracle_heartbeat_sec": None,
        "top10_holder_share_pct": 45.0,
        "top10_holder_delta_pts": None,
    }
    values.update(overrides)
    return values


def test_healthy_asset_is_normal_with_high_score_and_null_optionals() -> None:
    result = score_snapshot(healthy_inputs(), now=NOW)
    assert result["status"] == "Normal"
    assert result["peg_health_score"] == 100
    signals = result["signal_scores_json"]["signals"]
    assert signals["liquidity_drop"]["available"] is False
    assert signals["oracle_health"]["available"] is False
    assert signals["holder_concentration"]["available"] is False
    assert sum(signal["effective_weight_pct"] for signal in signals.values()) == pytest.approx(100)
    guidance = result["signal_scores_json"]["protocol_risk_guidance"]
    assert guidance["vectors"][-1]["state"] == "baseline"
    assert guidance["decision_support_only"] is True


@pytest.mark.parametrize(
    ("deviation", "expected"),
    [(0.30, "Watch"), (0.75, "Warning"), (1.50, "Critical")],
)
def test_price_deviation_threshold_tiers(deviation: float, expected: str) -> None:
    result = score_snapshot(
        healthy_inputs(dex_price_usd=1 + deviation / 100), now=NOW
    )
    assert result["signal_scores_json"]["signals"]["price_deviation"]["tier"] == expected
    assert result["status"] == expected


@pytest.mark.parametrize(
    ("zscore", "dominance", "expected"),
    [
        (2.0, 50.0, "Watch"),
        (3.0, 50.0, "Warning"),
        (4.0, 50.0, "Warning"),
        (None, 75.0, "Watch"),
        (None, 85.0, "Watch"),
    ],
)
def test_pool_skew_zscore_and_absolute_thresholds(
    zscore: float | None, dominance: float, expected: str
) -> None:
    result = score_snapshot(
        healthy_inputs(
            worst_pool_dominance_pct=dominance,
            pool_observations=[
                {
                    "pool_id": 4,
                    "dominance_pct": dominance,
                    "liquidity_usd": 1_000_000,
                    "stable_pair_eligible": True,
                }
            ],
            worst_pool_zscore=zscore,
        ),
        now=NOW,
    )
    pool_signal = result["signal_scores_json"]["signals"]["pool_skew"]
    assert pool_signal["tier"] == expected
    if expected == "Watch" and dominance >= 85:
        assert pool_signal["observed_tier"] == "Critical"
    if zscore is None:
        assert pool_signal["bootstrap_mode"] is True
        assert pool_signal["zscore"] is None


@pytest.mark.parametrize(
    ("change", "expected"),
    [(-20.0, "Watch"), (-35.0, "Warning"), (-50.0, "Critical")],
)
def test_liquidity_drop_threshold_tiers(change: float, expected: str) -> None:
    result = score_snapshot(
        healthy_inputs(liquidity_24h_change_pct=change), now=NOW
    )
    assert result["signal_scores_json"]["signals"]["liquidity_drop"]["tier"] == expected
    assert result["status"] == ("Warning" if expected == "Critical" else expected)


@pytest.mark.parametrize(
    ("spread", "expected"),
    [(0.25, "Watch"), (0.50, "Warning"), (1.00, "Critical")],
)
def test_oracle_spread_threshold_tiers(spread: float, expected: str) -> None:
    result = score_snapshot(
        healthy_inputs(dex_oracle_spread_pct=spread), now=NOW
    )
    assert result["signal_scores_json"]["signals"]["oracle_health"]["tier"] == expected
    assert result["status"] == expected


def test_oracle_age_at_two_heartbeats_is_watch() -> None:
    result = score_snapshot(
        healthy_inputs(oracle_age_sec=2, oracle_heartbeat_sec=1), now=NOW
    )
    oracle = result["signal_scores_json"]["signals"]["oracle_health"]
    assert oracle["tier"] == "Watch"
    assert oracle["raw"]["age_ratio"] == 2


@pytest.mark.parametrize(
    ("delta", "expected"),
    [(0.1, "Watch"), (5.0, "Warning"), (10.0, "Critical")],
)
def test_holder_delta_threshold_tiers(delta: float, expected: str) -> None:
    result = score_snapshot(
        healthy_inputs(top10_holder_delta_pts=delta), now=NOW
    )
    signal = result["signal_scores_json"]["signals"]["holder_concentration"]
    assert signal["tier"] == expected
    assert result["status"] == ("Warning" if expected == "Critical" else expected)


def test_critical_price_signal_overrides_weighted_average() -> None:
    result = score_snapshot(
        healthy_inputs(dex_price_usd=1.02, liquidity_24h_change_pct=0), now=NOW
    )
    assert result["peg_health_score"] is not None
    assert result["status"] == "Critical"


@pytest.mark.parametrize(
    "overrides",
    [
        {"dex_price_usd": None},
        {"worst_pool_dominance_pct": None, "pool_observations": []},
    ],
)
def test_missing_core_signal_forces_unknown(overrides: dict) -> None:
    result = score_snapshot(healthy_inputs(**overrides), now=NOW)
    assert result["peg_health_score"] is None
    assert result["status"] == "Unknown"


def test_stale_snapshot_forces_unknown() -> None:
    result = score_snapshot(
        healthy_inputs(captured_at=NOW - timedelta(minutes=21)), now=NOW
    )
    assert result["status"] == "Unknown"
    assert result["peg_health_score"] is None


def test_snapshot_within_clock_skew_tolerance_is_fresh() -> None:
    result = score_snapshot(
        healthy_inputs(captured_at=NOW + timedelta(seconds=60)),
        now=NOW,
    )
    assert result["status"] == "Normal"
    assert result["signal_scores_json"]["freshness"]["snapshot_age_sec"] == 0


@pytest.mark.parametrize(
    "captured_at",
    [None, "invalid timestamp", NOW + timedelta(seconds=61)],
)
def test_missing_invalid_or_future_snapshot_timestamp_forces_unknown(
    captured_at: datetime | str | None,
) -> None:
    result = score_snapshot(
        healthy_inputs(captured_at=captured_at),
        now=NOW,
    )
    assert result["status"] == "Unknown"
    assert result["peg_health_score"] is None
    assert result["signal_scores_json"]["freshness"]["snapshot"] == "stale"
    assert result["signal_scores_json"]["freshness"]["snapshot_age_sec"] is None


def test_missing_optional_signals_renormalize_without_fabricated_values() -> None:
    result = score_snapshot(
        healthy_inputs(
            liquidity_24h_change_pct=None,
            dex_oracle_spread_pct=None,
            top10_holder_delta_pts=None,
        ),
        now=NOW,
    )
    signals = result["signal_scores_json"]["signals"]
    assert signals["liquidity_drop"]["score"] is None
    assert signals["oracle_health"]["score"] is None
    assert signals["holder_concentration"]["score"] is None
    assert signals["price_deviation"]["effective_weight_pct"] == pytest.approx(58.3333)
    assert signals["pool_skew"]["effective_weight_pct"] == pytest.approx(41.6667)
    assert result["signal_scores_json"]["available_weight_pct"] == 60


def test_pool_zscore_requires_24_samples_and_full_24_hour_span() -> None:
    history = [
        {
            "captured_at": NOW - timedelta(hours=24 - index),
            "dominance_pct": 50 + (1 if index % 2 else -1) * 5,
        }
        for index in range(24)
    ]
    fallback = score_snapshot(
        healthy_inputs(
            worst_pool_dominance_pct=70,
            pool_observations=[
                {
                    "pool_id": 1,
                    "dominance_pct": 70,
                    "liquidity_usd": 1_000_000,
                    "stable_pair_eligible": True,
                }
            ],
            pool_history={1: history},
        ),
        now=NOW,
    )
    signal = fallback["signal_scores_json"]["signals"]["pool_skew"]
    assert signal["bootstrap_mode"] is True
    assert signal["zscore"] is None

    active_history = [
        {
            "captured_at": NOW - timedelta(hours=24 - index),
            "dominance_pct": 50 + (1 if index % 2 else -1) * 5,
        }
        for index in range(25)
    ]
    active = score_snapshot(
        healthy_inputs(
            worst_pool_dominance_pct=70,
            pool_observations=[
                {
                    "pool_id": 1,
                    "dominance_pct": 70,
                    "liquidity_usd": 1_000_000,
                    "stable_pair_eligible": True,
                }
            ],
            pool_history={1: active_history},
        ),
        now=NOW,
    )
    active_signal = active["signal_scores_json"]["signals"]["pool_skew"]
    assert active_signal["bootstrap_mode"] is False
    assert active_signal["zscore"] is not None


def test_volatile_pair_has_no_dominance_or_pool_skew_signal() -> None:
    usdc = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
    sol = "So11111111111111111111111111111111111111112"
    assert (
        compute_stable_pair_dominance_pct(
            sol,
            usdc,
            1_000_000,
            1,
            150,
            1,
            {usdc},
        )
        is None
    )
    result = score_snapshot(
        healthy_inputs(
            worst_pool_dominance_pct=None,
            pool_observations=[
                {
                    "pool_id": 99,
                    "dominance_pct": None,
                    "liquidity_usd": 50_000_000,
                    "stable_pair_eligible": False,
                }
            ],
        ),
        now=NOW,
    )
    assert result["status"] == "Unknown"
    assert result["signal_scores_json"]["signals"]["pool_skew"]["available"] is False


def test_collector_excludes_volatile_pairs_and_weights_stable_pool_dominance() -> None:
    usdc = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
    usdt = "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"
    sol = "So11111111111111111111111111111111111111112"
    pools = [
        {"pool_address": "volatile", "is_canary_pool": False},
        {"pool_address": "stable-large", "is_canary_pool": False},
        {"pool_address": "stable-small", "is_canary_pool": True},
    ]
    provider = {
        "volatile": {
            "base_mint_address": sol,
            "quote_mint_address": usdc,
            "base_price_usd": Decimal("150"),
            "quote_price_usd": Decimal("0.70"),
            "liquidity_usd": Decimal("1000000"),
        },
        "stable-large": {
            "base_mint_address": usdt,
            "quote_mint_address": usdc,
            "base_price_usd": Decimal("1"),
            "quote_price_usd": Decimal("0.99"),
            "liquidity_usd": Decimal("1000000"),
        },
        "stable-small": {
            "base_mint_address": usdt,
            "quote_mint_address": usdc,
            "base_price_usd": Decimal("1"),
            "quote_price_usd": Decimal("1.01"),
            "liquidity_usd": Decimal("50000"),
        },
    }

    def mapping(address, mint_a, mint_b, vault_a, vault_b):
        return {
            "pool_address": address,
            "mint_a": mint_a,
            "mint_b": mint_b,
            "decimals_a": 6,
            "decimals_b": 6,
            "vault_a": vault_a,
            "vault_b": vault_b,
        }

    vaults = {
        "volatile": mapping("volatile", sol, usdc, "v1", "v2"),
        "stable-large": mapping("stable-large", usdt, usdc, "v3", "v4"),
        "stable-small": mapping("stable-small", usdt, usdc, "v5", "v6"),
    }
    balances = {
        "v1": {"mint": sol, "decimals": 6, "amount": Decimal("10")},
        "v2": {"mint": usdc, "decimals": 6, "amount": Decimal("1")},
        "v3": {"mint": usdt, "decimals": 6, "amount": Decimal("80")},
        "v4": {"mint": usdc, "decimals": 6, "amount": Decimal("20")},
        "v5": {"mint": usdt, "decimals": 6, "amount": Decimal("100")},
        "v6": {"mint": usdc, "decimals": 6, "amount": Decimal("0")},
    }
    snapshot, pool_records = _compute_metrics(
        {"symbol": "USDC", "mint_address": usdc},
        pools,
        provider,
        vaults,
        balances,
        {usdc, usdt},
        {},
        {},
        None,
        None,
        NOW,
    )
    by_address = {pool["pool_address"]: data for pool, data in pool_records}
    assert by_address["volatile"]["dominance_pct"] is None
    expected_large_dominance = (
        Decimal("80") / (Decimal("80") + Decimal("20") * Decimal("0.99")) * 100
    )
    assert by_address["stable-large"]["dominance_pct"] == expected_large_dominance
    assert by_address["stable-small"]["dominance_pct"] == Decimal("100")
    assert snapshot["worst_pool_dominance_pct"] == expected_large_dominance
    assert snapshot["dex_price_usd"] == (
        Decimal("0.99") * Decimal("1000000")
        + Decimal("1.01") * Decimal("50000")
    ) / Decimal("1050000")
    assert snapshot["total_liquidity_usd"] == Decimal("1050000")


def test_healthy_near_peg_clmm_bootstrap_skew_is_capped_at_watch() -> None:
    result = score_snapshot(
        healthy_inputs(
            dex_price_usd=1.000055,
            worst_pool_dominance_pct=99.99,
            pool_observations=[
                {
                    "pool_id": 3,
                    "dominance_pct": 99.99,
                    "liquidity_usd": 1_000_000,
                    "stable_pair_eligible": True,
                }
            ],
        ),
        now=NOW,
    )
    signal = result["signal_scores_json"]["signals"]["pool_skew"]
    assert signal["bootstrap_mode"] is True
    assert signal["observed_tier"] == "Critical"
    assert result["status"] == "Watch"


def test_active_pool_skew_solo_is_capped_at_warning() -> None:
    result = score_snapshot(
        healthy_inputs(
            dex_price_usd=1.000055,
            worst_pool_dominance_pct=90,
            worst_pool_zscore=3.2,
            pool_observations=[
                {
                    "pool_id": 3,
                    "dominance_pct": 90,
                    "liquidity_usd": 1_000_000,
                    "stable_pair_eligible": True,
                }
            ],
        ),
        now=NOW,
    )
    signal = result["signal_scores_json"]["signals"]["pool_skew"]
    assert signal["bootstrap_mode"] is False
    assert signal["tier"] == "Warning"
    assert result["status"] == "Warning"


def test_small_stable_pool_is_canary_only_and_not_core_skew_evidence() -> None:
    result = score_snapshot(
        healthy_inputs(
            worst_pool_dominance_pct=None,
            pool_observations=[
                {
                    "pool_id": 7,
                    "dominance_pct": 99,
                    "liquidity_usd": 99_999,
                    "stable_pair_eligible": True,
                }
            ],
        ),
        now=NOW,
    )
    signal = result["signal_scores_json"]["signals"]["pool_skew"]
    assert signal["available"] is False
    assert signal["raw"]["canary_pools"][0]["pool_id"] == 7
    assert result["status"] == "Unknown"


def test_designated_canary_skew_is_classified_separately_from_main_pool_status() -> None:
    result = score_snapshot(
        healthy_inputs(
            worst_pool_dominance_pct=50,
            pool_observations=[
                {
                    "pool_id": 1,
                    "dominance_pct": 50,
                    "liquidity_usd": 1_000_000,
                    "stable_pair_eligible": True,
                },
                {
                    "pool_id": 2,
                    "dominance_pct": 80,
                    "liquidity_usd": 200_000,
                    "is_canary_pool": True,
                    "stable_pair_eligible": True,
                },
            ],
        ),
        now=NOW,
    )
    guidance = result["signal_scores_json"]["protocol_risk_guidance"]
    canary = next(item for item in guidance["vectors"] if item["id"] == "canary_pool_pre_depeg_drain")
    assert canary["state"] == "elevated"
    assert "Designated canary" in canary["evidence"][0]


def test_missing_canary_reading_prevents_false_clear() -> None:
    guidance = classify_exploit_vectors(
        {
            "signals": {
                "pool_skew": {
                    "raw": {
                        "canary_pools": [
                            {"pool_id": 1, "dominance_pct": 50},
                            {"pool_id": 2, "dominance_pct": None},
                        ]
                    }
                }
            }
        },
        {},
        "Normal",
    )
    canary = next(
        item
        for item in guidance["vectors"]
        if item["id"] == "canary_pool_pre_depeg_drain"
    )
    assert canary["state"] == "unknown"


def test_exploit_vector_classifier_marks_oracle_lag_and_protocol_guardrails() -> None:
    result = score_snapshot(
        healthy_inputs(dex_oracle_spread_pct=0.5),
        now=NOW,
    )
    guidance = result["signal_scores_json"]["protocol_risk_guidance"]
    oracle = next(item for item in guidance["vectors"] if item["id"] == "oracle_lag_borrow_arbitrage")
    assert oracle["state"] == "elevated"
    assert "minimum of DEX and oracle marks" in oracle["recommended_guardrails"]["lending_protocols"]


def test_active_authority_flags_are_elevated_registry_risk_not_contract_findings() -> None:
    guidance = classify_exploit_vectors(
        {"signals": {}},
        {
            "mint_authority_active": True,
            "freeze_authority_active": False,
            "authority_metadata_source": "verified registry configuration",
        },
        "Unknown",
    )
    concentration = next(
        item for item in guidance["vectors"]
        if item["id"] == "concentration_authority_tail_risk"
    )
    assert concentration["state"] == "elevated"
    assert "verified registry configuration" in concentration["evidence"][0]
    assert "not smart-contract audits" in guidance["disclaimer"]


def test_missing_exploit_vector_evidence_stays_unknown_not_clear() -> None:
    guidance = classify_exploit_vectors({}, {}, "Unknown")
    assert all(
        item["state"] == "unknown"
        for item in guidance["vectors"][:-1]
    )
    assert guidance["summary_label"] == "Stress status · vector evidence incomplete"


def test_signal_metadata_is_json_serializable_with_decimal_pool_values() -> None:
    result = score_snapshot(
        healthy_inputs(
            worst_pool_dominance_pct=Decimal("90"),
            pool_observations=[
                {
                    "pool_id": 7,
                    "dominance_pct": Decimal("90"),
                    "liquidity_usd": Decimal("250000"),
                    "stable_pair_eligible": True,
                }
            ],
        ),
        now=NOW,
    )
    json.dumps(result["signal_scores_json"])


@pytest.mark.parametrize(
    ("price", "expected"),
    [(1.0075, "Warning"), (1.015, "Critical")],
)
def test_real_peg_stress_still_escalates(price: float, expected: str) -> None:
    result = score_snapshot(
        healthy_inputs(
            dex_price_usd=price,
            worst_pool_dominance_pct=90,
            pool_observations=[
                {
                    "pool_id": 3,
                    "dominance_pct": 90,
                    "liquidity_usd": 1_000_000,
                    "stable_pair_eligible": True,
                }
            ],
        ),
        now=NOW,
    )
    assert result["status"] == expected


def test_methodology_change_does_not_hold_previous_calibration_status() -> None:
    previous = {
        "status": "Critical",
        "signal_scores_json": {
            "methodology_version": "1.0",
            "hysteresis": {"recovery_count": 1},
            "signals": {},
        },
    }
    result = score_snapshot(healthy_inputs(), now=NOW, previous=previous)
    assert result["status"] == "Normal"
    assert result["signal_scores_json"]["hysteresis"]["held"] is False
    assert result["signal_scores_json"]["hysteresis"]["reason"] == "methodology_version_changed"


def test_hysteresis_holds_warning_until_two_readings_clear_recovery_margin() -> None:
    prior = score_snapshot(
        healthy_inputs(dex_price_usd=1.008), now=NOW
    )
    prior["captured_at"] = NOW
    prior_state = {
        "status": prior["status"],
        "signal_scores_json": prior["signal_scores_json"],
    }
    assert prior["status"] == "Warning"

    recovery_one = score_snapshot(
        healthy_inputs(dex_price_usd=1.005),
        now=NOW + timedelta(minutes=10),
        previous=prior_state,
    )
    assert recovery_one["status"] == "Warning"
    assert recovery_one["signal_scores_json"]["hysteresis"]["recovery_count"] == 1

    prior_state = {
        "status": recovery_one["status"],
        "signal_scores_json": recovery_one["signal_scores_json"],
    }
    recovery_two = score_snapshot(
        healthy_inputs(dex_price_usd=1.001),
        now=NOW + timedelta(minutes=20),
        previous=prior_state,
    )
    assert recovery_two["status"] == "Normal"


def test_pool_skew_hysteresis_recovers_after_two_readings_with_weighted_key() -> None:
    previous = {
        "status": "Warning",
        "signal_scores_json": {
            "signals": {
                "pool_skew": {
                    "available": True,
                    "tier": "Warning",
                    "raw": {
                        "liquidity_weighted_stable_pair_dominance_pct": 75,
                        "zscore": 3,
                    },
                }
            }
        },
    }
    recovered_inputs = healthy_inputs(
        worst_pool_dominance_pct=55,
        worst_pool_zscore=1.5,
        pool_observations=[
            {
                "pool_id": 1,
                "dominance_pct": 55,
                "liquidity_usd": 1_000_000,
                "stable_pair_eligible": True,
            }
        ],
    )

    recovery_one = score_snapshot(
        recovered_inputs,
        now=NOW,
        previous=previous,
    )
    assert recovery_one["status"] == "Warning"
    assert recovery_one["signal_scores_json"]["hysteresis"]["recovery_count"] == 1

    second_inputs = dict(recovered_inputs)
    second_inputs["captured_at"] = NOW + timedelta(minutes=10)
    recovery_two = score_snapshot(
        second_inputs,
        now=NOW + timedelta(minutes=10),
        previous={
            "status": recovery_one["status"],
            "signal_scores_json": recovery_one["signal_scores_json"],
        },
    )
    assert recovery_two["status"] == "Normal"
    assert recovery_two["signal_scores_json"]["hysteresis"]["recovery_count"] == 2


def test_missing_data_does_not_count_as_hysteresis_recovery() -> None:
    previous = {
        "status": "Warning",
        "signal_scores_json": {
            "hysteresis": {"recovery_count": 1},
            "signals": {
                "price_deviation": {
                    "available": True,
                    "tier": "Warning",
                }
            },
        },
    }
    result = score_snapshot(
        healthy_inputs(dex_price_usd=None),
        now=NOW,
        previous=previous,
    )
    assert result["status"] == "Unknown"
    assert result["signal_scores_json"]["hysteresis"]["recovery_count"] == 0


@pytest.mark.parametrize(
    ("name", "tier", "prior_raw", "boundary_raw", "recovered_raw"),
    [
        ("price_deviation", "Warning", {"deviation_pct": 0.75}, {"deviation_pct": 0.60}, {"deviation_pct": 0.599}),
        ("price_deviation", "Critical", {"deviation_pct": 1.5}, {"deviation_pct": 1.20}, {"deviation_pct": 1.199}),
        ("pool_skew", "Warning", {"worst_pool_dominance_pct": 75, "zscore": 3}, {"worst_pool_dominance_pct": 70, "zscore": 2.5}, {"worst_pool_dominance_pct": 69.9, "zscore": 2.49}),
        ("pool_skew", "Critical", {"worst_pool_dominance_pct": 85, "zscore": 4}, {"worst_pool_dominance_pct": 80, "zscore": 3.5}, {"worst_pool_dominance_pct": 79.9, "zscore": 3.49}),
        ("liquidity_drop", "Warning", {"change_24h_pct": -35}, {"change_24h_pct": -30}, {"change_24h_pct": -29.9}),
        ("liquidity_drop", "Critical", {"change_24h_pct": -50}, {"change_24h_pct": -45}, {"change_24h_pct": -44.9}),
        ("oracle_health", "Warning", {"spread_pct": 0.5}, {"spread_pct": 0.4}, {"spread_pct": 0.399}),
        ("oracle_health", "Critical", {"spread_pct": 1}, {"spread_pct": 0.9}, {"spread_pct": 0.899}),
        ("holder_concentration", "Warning", {"delta_pts": 5}, {"delta_pts": 4}, {"delta_pts": 3.99}),
        ("holder_concentration", "Critical", {"delta_pts": 10}, {"delta_pts": 9}, {"delta_pts": 8.99}),
    ],
)
def test_status_recovery_requires_crossing_each_configured_margin(
    name: str,
    tier: str,
    prior_raw: dict,
    boundary_raw: dict,
    recovered_raw: dict,
) -> None:
    previous = {
        "status": tier,
        "signal_scores_json": {
            "signals": {
                name: {
                    "available": True,
                    "tier": tier,
                    "raw": prior_raw,
                }
            }
        },
    }

    def evaluate(raw: dict):
        return apply_hysteresis(
            "Watch",
            {name: {"available": True, "tier": "Normal", "raw": raw}},
            previous,
            recovery_count=0,
        )[1]

    assert evaluate(boundary_raw)["recovery_ready"] is False
    assert evaluate(recovered_raw)["recovery_ready"] is True
