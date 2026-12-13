import math
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from scoring import (  # noqa: E402
    METHODOLOGY_VERSION,
    WEIGHTS,
    apply_hysteresis,
    build_protocol_parameters,
    exit_slippage_pct,
    score_snapshot,
)
from collect import (  # noqa: E402
    _compute_metrics,
    exit_depth_usd,
    realized_volatility_pct,
    reserve_weighted_median_price,
)

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)


def flat_candles(count: int = 60, close: float = 1.0) -> list[dict]:
    return [
        {
            "timestamp": NOW - timedelta(minutes=count - index),
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": 10.0,
        }
        for index in range(count)
    ]


def healthy_inputs(**overrides):
    values = {
        "captured_at": NOW,
        "dex_price_usd": 1.0,
        "minute_candles": flat_candles(),
        "pool_prices": [
            {"price_usd": 1.0, "liquidity_usd": 40_000_000.0},
            {"price_usd": 1.00005, "liquidity_usd": 10_000_000.0},
        ],
        "total_stable_liquidity_usd": 50_000_000.0,
        "active_pool_count": 2,
        "pool_count_delta_24h": 0,
        "reserve_decay_24h_pct": 0.0,
        "volume_24h_usd": 2_000_000.0,
        "volume_m5_usd": 4_000.0,
        "buys_m5": 100,
        "sells_m5": 100,
        "buyers_m5": 60,
        "sellers_m5": 60,
        "price_change_m5_pct": 0.0,
        "non_exchange_top10_pct": 10.0,
        "exchange_share_pct": 70.0,
        "holder_churn_24h_pct": 0.0,
        "dispersion_bps": 5.0,
        "pool_prices_within_15bps_pct": 1.0,
    }
    values.update(overrides)
    return values


def test_methodology_is_six_pillar_v2() -> None:
    assert METHODOLOGY_VERSION == "2.0"
    assert WEIGHTS == {
        "peg_stability": 25.0,
        "exit_depth": 25.0,
        "liquidity_health": 20.0,
        "sell_pressure": 15.0,
        "holder_risk": 10.0,
        "cross_pool_spread": 5.0,
    }
    assert sum(WEIGHTS.values()) == 100.0


def test_healthy_asset_scores_normal_with_protocol_parameters() -> None:
    result = score_snapshot(healthy_inputs(), now=NOW, asset_meta={"symbol": "TEST"})
    payload = result["signal_scores_json"]

    assert result["status"] == "Normal"
    assert result["peg_health_score"] >= 90
    assert set(payload["signals"]) == set(WEIGHTS)
    assert payload["available_signal_count"] == 6

    parameters = payload["protocol_parameters"]
    assert parameters["risk_tier"] == "Normal"
    assert parameters["suggested_max_ltv_pct"] == 90
    assert parameters["suggested_liquidation_threshold_pct"] == 95
    assert parameters["recommended_supply_cap_usd"] == pytest.approx(
        payload["signals"]["exit_depth"]["raw"]["exit_depth_2pct_usd"] * 10
    )


@pytest.mark.parametrize(
    ("price", "expected_tier"),
    [
        (1.0, "Normal"),
        (0.9975, "Watch"),
        (0.9940, "Warning"),
        (0.9875, "Critical"),
    ],
)
def test_peg_deviation_drives_pillar_tier(price: float, expected_tier: str) -> None:
    result = score_snapshot(healthy_inputs(dex_price_usd=price), now=NOW)
    pillar = result["signal_scores_json"]["signals"]["peg_stability"]
    assert pillar["tier"] == expected_tier


def test_sustained_intraday_depeg_lowers_persistence_score() -> None:
    candles = flat_candles()
    for candle in candles[-15:]:
        candle["close"] = 0.992
    result = score_snapshot(healthy_inputs(minute_candles=candles), now=NOW)
    peg = result["signal_scores_json"]["signals"]["peg_stability"]
    assert peg["raw"]["persistence_15m"] == pytest.approx(1.0)
    assert peg["raw"]["persistence_1h"] == pytest.approx(0.25)
    assert peg["score"] == pytest.approx(100.0 * (1 - 0.7 * 1.0 - 0.3 * 0.25), abs=0.01)


def test_exit_slippage_and_score_bands() -> None:
    # Constant-product inverse of the 2% depth curve.
    assert exit_slippage_pct(10_000_000.0, 8_000_000_000.0) == pytest.approx(0.5006, abs=0.001)
    assert exit_slippage_pct(1_000_000.0, 0) is None

    deep = score_snapshot(
        healthy_inputs(total_stable_liquidity_usd=80_000_000.0), now=NOW
    )["signal_scores_json"]["signals"]["exit_depth"]
    warning = score_snapshot(
        healthy_inputs(total_stable_liquidity_usd=200_000.0), now=NOW
    )["signal_scores_json"]["signals"]["exit_depth"]
    critical = score_snapshot(
        healthy_inputs(total_stable_liquidity_usd=40_000.0), now=NOW
    )["signal_scores_json"]["signals"]["exit_depth"]

    assert deep["score"] >= 92
    assert deep["tier"] == "Normal"
    assert warning["tier"] == "Warning"
    assert critical["tier"] == "Critical"
    assert deep["raw"]["slippage_10m_pct"] < 0.65

    decayed = score_snapshot(
        healthy_inputs(
            total_stable_liquidity_usd=80_000_000.0, reserve_decay_24h_pct=-15.0
        ),
        now=NOW,
    )["signal_scores_json"]["signals"]["exit_depth"]
    assert decayed["raw"]["reserve_decay_penalty_pts"] == pytest.approx(4.0)
    assert decayed["score"] < deep["score"]


def test_liquidity_health_and_sell_pressure_scoring() -> None:
    result = score_snapshot(
        healthy_inputs(volume_24h_usd=9_000_000.0, sells_m5=300, buys_m5=100),
        now=NOW,
    )
    signals = result["signal_scores_json"]["signals"]

    assert signals["liquidity_health"]["raw"]["vol_to_liq_ratio"] == pytest.approx(0.18)
    assert signals["liquidity_health"]["score"] >= 90
    assert signals["liquidity_health"]["tier"] == "Normal"
    assert signals["sell_pressure"]["raw"]["sell_pressure_ratio"] == pytest.approx(0.75)
    assert signals["sell_pressure"]["score"] <= 74

    elevated = score_snapshot(
        healthy_inputs(volume_24h_usd=75_000_000.0), now=NOW
    )["signal_scores_json"]["signals"]["liquidity_health"]
    assert elevated["raw"]["vol_to_liq_ratio"] == pytest.approx(1.5)
    assert 55 <= elevated["score"] <= 74
    assert elevated["tier"] == "Warning"


def test_coordinated_sell_caps_sell_pressure_pillar() -> None:
    result = score_snapshot(
        healthy_inputs(
            volume_24h_usd=288_000.0,
            volume_m5_usd=4_500.0,
            sells_m5=80,
            buys_m5=20,
            price_change_m5_pct=-0.8,
        ),
        now=NOW,
    )
    raw = result["signal_scores_json"]["signals"]["sell_pressure"]["raw"]
    assert raw["coordinated_sell"] is True
    assert raw["volume_surge_5m"] > 3.0
    assert result["signal_scores_json"]["signals"]["sell_pressure"]["score"] <= 45


def test_low_trade_sell_pressure_stays_normal() -> None:
    result = score_snapshot(
        healthy_inputs(sells_m5=3, buys_m5=1), now=NOW, asset_meta={"symbol": "USDE"}
    )
    signal = result["signal_scores_json"]["signals"]["sell_pressure"]
    # Observed ratio is still reported honestly, but the thin window never flags.
    assert signal["raw"]["sell_pressure_ratio"] == pytest.approx(0.75)
    assert signal["tier"] == "Normal"


def test_holder_risk_thresholds_and_cross_pool_glitch_filter() -> None:
    concentrated = score_snapshot(
        healthy_inputs(non_exchange_top10_pct=60.0), now=NOW
    )["signal_scores_json"]["signals"]["holder_risk"]
    assert concentrated["score"] >= 90
    assert concentrated["tier"] == "Normal"

    watch = score_snapshot(
        healthy_inputs(non_exchange_top10_pct=90.0), now=NOW
    )["signal_scores_json"]["signals"]["holder_risk"]
    assert watch["tier"] == "Watch"

    warning = score_snapshot(
        healthy_inputs(non_exchange_top10_pct=96.0), now=NOW
    )["signal_scores_json"]["signals"]["holder_risk"]
    assert 60 <= warning["score"] <= 77
    assert warning["tier"] == "Warning"

    churny = score_snapshot(
        healthy_inputs(non_exchange_top10_pct=60.0, holder_churn_24h_pct=5.0), now=NOW
    )["signal_scores_json"]["signals"]["holder_risk"]
    assert churny["raw"]["churn_penalty_pts"] == pytest.approx(6.0)

    glitch = score_snapshot(
        healthy_inputs(dispersion_bps=25.0, pool_prices_within_15bps_pct=0.9),
        now=NOW,
    )["signal_scores_json"]["signals"]["cross_pool_spread"]
    assert glitch["raw"]["single_pool_glitch"] is True
    assert glitch["score"] >= 85

    genuine = score_snapshot(
        healthy_inputs(dispersion_bps=60.0, pool_prices_within_15bps_pct=0.2),
        now=NOW,
    )["signal_scores_json"]["signals"]["cross_pool_spread"]
    assert genuine["raw"]["single_pool_glitch"] is False
    assert genuine["score"] < 50


def test_protocol_parameter_bands_and_immediate_escalation() -> None:
    pillars = {
        "exit_depth": {"raw": {"exit_depth_2pct_usd": 1_000_000.0}},
        "sell_pressure": {"raw": {"sell_pressure_ratio": 0.8}},
    }
    for status, expected in (
        ("Normal", (90, 95, 10_000_000.0)),
        ("Watch", (80, 90, 5_000_000.0)),
        ("Warning", (60, 80, 2_000_000.0)),
        ("Critical", (30, 60, 0.0)),
    ):
        parameters = build_protocol_parameters(status=status, pillars=pillars)
        assert parameters["suggested_max_ltv_pct"] == expected[0]
        assert parameters["suggested_liquidation_threshold_pct"] == expected[1]
        assert parameters["recommended_supply_cap_usd"] == pytest.approx(expected[2])
    assert parameters["immediate_escalation"] is True

    unknown = build_protocol_parameters(status="Unknown", pillars=pillars)
    assert unknown["suggested_max_ltv_pct"] is None
    assert unknown["recommended_supply_cap_usd"] is None


def test_missing_price_forces_unknown() -> None:
    result = score_snapshot(
        healthy_inputs(dex_price_usd=None, pool_prices=[]), now=NOW
    )
    assert result["status"] == "Unknown"
    assert result["peg_health_score"] is None
    assert (
        result["signal_scores_json"]["protocol_parameters"]["suggested_max_ltv_pct"]
        is None
    )


def test_stale_and_future_snapshots_are_unknown() -> None:
    stale = score_snapshot(
        healthy_inputs(captured_at=NOW - timedelta(minutes=61)), now=NOW
    )
    future = score_snapshot(
        healthy_inputs(captured_at=NOW + timedelta(seconds=61)), now=NOW
    )
    assert stale["status"] == "Unknown"
    assert future["status"] == "Unknown"
    assert future["signal_scores_json"]["freshness"]["snapshot"] == "stale"


def test_missing_optional_pillars_renormalize_weights() -> None:
    result = score_snapshot(
        healthy_inputs(
            non_exchange_top10_pct=None,
            dispersion_bps=None,
            pool_prices_within_15bps_pct=None,
            active_pool_count=0,
        ),
        now=NOW,
    )
    payload = result["signal_scores_json"]
    signals = payload["signals"]

    assert payload["available_weight_pct"] == pytest.approx(85.0)
    assert signals["holder_risk"]["available"] is False
    assert signals["peg_stability"]["effective_weight_pct"] == pytest.approx(
        25.0 / 85.0 * 100, abs=0.001
    )
    assert result["peg_health_score"] is not None


def test_hysteresis_never_holds_a_healthy_90_plus_score() -> None:
    held, state = apply_hysteresis(
        "Normal",
        previous_status="Warning",
        previous_age_seconds=900.0,
        recovery_count=0,
        score=94.0,
    )
    assert held == "Normal"
    assert state["held"] is False

    once, state = apply_hysteresis(
        "Watch",
        previous_status="Warning",
        previous_age_seconds=900.0,
        recovery_count=0,
        score=80.0,
    )
    assert once == "Warning"
    assert state["held"] is True

    twice, _ = apply_hysteresis(
        "Watch",
        previous_status="Warning",
        previous_age_seconds=900.0,
        recovery_count=1,
        score=80.0,
    )
    assert twice == "Watch"


def test_exit_depth_math_matches_chaos_labs_buffer() -> None:
    liquidity = 1_000_000.0
    expected = (liquidity / 2) * (math.sqrt(1.02) - 1)
    assert exit_depth_usd(liquidity, 0.02) == pytest.approx(round(expected, 2))
    assert exit_depth_usd(None, 0.02) is None


def test_reserve_weighted_median_price_prefers_largest_reserve() -> None:
    observations = [
        {"price_usd": Decimal("0.99"), "liquidity_usd": Decimal("1")},
        {"price_usd": Decimal("1.001"), "liquidity_usd": Decimal("100")},
        {"price_usd": Decimal("1.02"), "liquidity_usd": Decimal("2")},
    ]
    assert reserve_weighted_median_price(observations) == Decimal("1.001")
    assert reserve_weighted_median_price([]) is None


def test_realized_volatility_uses_observed_returns_only() -> None:
    history = [
        {"captured_at": NOW - timedelta(hours=2), "dex_price_usd": Decimal("1.0")},
        {"captured_at": NOW - timedelta(hours=1), "dex_price_usd": Decimal("1.001")},
        {"captured_at": NOW, "dex_price_usd": Decimal("1.0005")},
    ]
    value = realized_volatility_pct(history)
    assert value == pytest.approx(0.079041, abs=1e-5)


def test_collector_aggregates_cross_asset_stable_pools_and_skips_volatile_pools() -> None:
    asset = {"symbol": "USDC", "mint_address": "MINT_USDC"}
    pools = [{"pool_address": "shared-pool"}, {"pool_address": "volatile-pool"}]
    provider = {
        "shared-pool": {
            "base_mint_address": "MINT_USDC",
            "quote_mint_address": "MINT_PYUSD",
            "base_price_usd": Decimal("0.9998"),
            "quote_price_usd": Decimal("1.0001"),
            "liquidity_usd": Decimal("1000000"),
            "volume_24h_usd": Decimal("500000"),
            "volume_m5_usd": Decimal("1200"),
            "price_change_m5_pct": Decimal("0.05"),
            "buys_m5": 4,
            "sells_m5": 3,
            "buyers_m5": 2,
            "sellers_m5": 2,
            "base_symbol": "USDC",
            "quote_symbol": "PYUSD",
            "dex_name": "Orca",
        },
        "volatile-pool": {
            "base_mint_address": "MINT_MONERO",
            "quote_mint_address": "MINT_USDC",
            "base_price_usd": Decimal("150"),
            "quote_price_usd": Decimal("1.0"),
            "liquidity_usd": Decimal("5000000000"),
            "volume_24h_usd": Decimal("900000000"),
            "base_symbol": "MONERO",
            "quote_symbol": "USDC",
            "dex_name": "Raydium",
        },
    }
    snapshot, pool_records = _compute_metrics(
        asset,
        pools,
        provider,
        {"MINT_USDC", "MINT_PYUSD"},
        flat_candles(),
        {"price_usd": Decimal("1.0"), "total_reserve_in_usd": Decimal("2000000")},
        {
            "non_exchange_top10_pct": 42.0,
            "exchange_share_pct": 55.0,
        },
        None,
        None,
        NOW,
        own_pool_addresses={"shared-pool"},
    )

    assert len(pool_records) == 1
    assert snapshot["dex_price_usd"] == Decimal("0.9998")
    assert snapshot["total_liquidity_usd"] == pytest.approx(1_000_000.0)
    assert snapshot["_score_inputs"]["volume_m5_usd"] == pytest.approx(1_200.0)
    assert snapshot["_score_inputs"]["buys_m5"] == 4
    assert snapshot["_score_inputs"]["dispersion_bps"] is None
    scored = score_snapshot({**snapshot, **snapshot["_score_inputs"]}, now=NOW)
    assert scored["peg_health_score"] is not None


def test_collector_falls_back_to_token_level_price_and_reserve() -> None:
    asset = {"symbol": "USDS", "mint_address": "MINT_USDS"}
    snapshot, pool_records = _compute_metrics(
        asset,
        [{"pool_address": "missing-pool"}],
        {"missing-pool": None},
        {"MINT_USDS"},
        [],
        {
            "price_usd": Decimal("1.0004"),
            "total_reserve_in_usd": Decimal("7500000"),
            "volume_24h_usd": Decimal("250000"),
        },
        None,
        None,
        None,
        NOW,
    )
    assert pool_records == []
    assert snapshot["dex_price_usd"] == Decimal("1.0004")
    assert snapshot["total_liquidity_usd"] == pytest.approx(7_500_000.0)
    assert snapshot["_score_inputs"]["volume_24h_usd"] == pytest.approx(250_000.0)
    scored = score_snapshot({**snapshot, **snapshot["_score_inputs"]}, now=NOW)
    assert scored["peg_health_score"] is not None
    assert scored["status"] != "Unknown"
