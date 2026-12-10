import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from build_replays import (  # noqa: E402
    _alert_reason,
    _write_replays,
    parse_ohlcv_payload,
    run_replay,
)


FIXTURE_PATH = ROOT / "tests" / "fixtures" / "replays" / "ohlcv_parser_contract.json"
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def test_ohlcv_parser_preserves_null_volume_and_rejects_invalid_candles() -> None:
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    observations = parse_ohlcv_payload(fixture["payload"])

    assert len(observations) == 3
    assert observations[1]["volume_usd"] is None
    assert observations[0]["close_usd"] == pytest.approx(1.001)
    assert observations[0]["captured_at"] < observations[-1]["captured_at"]


def test_aggregate_score_alert_reason_is_not_misreported_as_persistence() -> None:
    signal_json = {
        "signals": {
            "price_deviation": {"available": True, "tier": "Watch"},
            "pool_skew": {"available": True, "tier": "Normal"},
        }
    }

    assert _alert_reason(signal_json) == "aggregate health score threshold"


def test_ohlcv_only_replay_uses_production_scoring_and_keeps_missing_signals_null() -> None:
    observations = [
        {
            "captured_at": NOW,
            "close_usd": 1.008,
            "volume_usd": 12_345.0,
            "price_source": "recorded_test_input",
        },
        {
            "captured_at": NOW + timedelta(hours=1),
            "close_usd": 1.009,
            "volume_usd": None,
            "price_source": "recorded_test_input",
        },
    ]

    replay = run_replay(
        replay_id="offline-ohlcv-contract",
        symbol="USDC",
        name="USD Coin",
        source="unit-test input only",
        pool_address="test-pool",
        dex_name="test DEX",
        observations=observations,
        scope_note="Test-only input; no historical market values are persisted.",
        data_scope="unit-test contract",
        historical_ohlcv=True,
    )

    assert all(point["status"] == "Unknown" for point in replay["points"])
    assert all(point["peg_health_score"] is None for point in replay["points"])
    assert replay["mechanism_lesson"]["title"] == "Thin-Pool Volatility / Potential CLMM Liquidity Gap"
    assert "composite score and status remain Unknown" in replay["mechanism_lesson"]["evidence_limit"]
    for point in replay["points"]:
        signals = point["signal_scores_json"]["signals"]
        assert signals["price_deviation"]["available"] is True
        assert signals["pool_skew"]["available"] is False
        assert signals["pool_skew"]["score"] is None
        assert signals["liquidity_drop"]["raw"]["change_24h_pct"] is None
        assert signals["oracle_health"]["raw"]["spread_pct"] is None
        assert signals["holder_concentration"]["raw"]["top10_share_pct"] is None
    assert replay["total_alerts_fired"] == 0


def test_replay_uses_production_persistence_and_cooldown_alert_rules() -> None:
    observations = [
        {
            "captured_at": NOW + timedelta(minutes=15 * index),
            "close_usd": 1.008,
            "_score_inputs": {
                "dex_price_usd": 1.008,
                "worst_pool_dominance_pct": 50.0,
                "pool_observations": [
                    {
                        "pool_id": 41,
                        "dominance_pct": 50.0,
                        "liquidity_usd": 1_000_000.0,
                        "stable_pair_eligible": True,
                    }
                ],
                "liquidity_24h_change_pct": None,
                "dex_oracle_spread_pct": None,
                "oracle_age_sec": None,
                "oracle_heartbeat_sec": None,
                "top10_holder_share_pct": None,
                "top10_holder_delta_pts": None,
            },
        }
        for index in range(3)
    ]

    replay = run_replay(
        replay_id="offline-alert-contract",
        symbol="USDC",
        name="USD Coin",
        source="unit-test input only",
        pool_address="test-pool",
        dex_name="test DEX",
        observations=observations,
        scope_note="Test-only scoring input; not a market replay.",
        data_scope="unit-test contract",
        historical_ohlcv=False,
        expected_interval_minutes=15,
    )

    assert [point["status"] for point in replay["points"]] == [
        "Warning",
        "Warning",
        "Warning",
    ]
    assert replay["total_alerts_fired"] == 1
    assert replay["alerts"][0]["triggered_at"] == (
        NOW + timedelta(minutes=15)
    ).isoformat().replace("+00:00", "Z")
    assert replay["alerts"][0]["consecutive_breaches"] == 2
    assert replay["mechanism_lesson"]["title"] == "Stable-Pool Skew & Peg-Price Divergence"
    assert "oracle-lag mechanism cannot be confirmed" in replay["mechanism_lesson"]["evidence_limit"]


def test_replay_dataset_writes_valid_json_without_market_interpolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    episode = run_replay(
        replay_id="offline-json-contract",
        symbol="USDC",
        name="USD Coin",
        source="unit-test input only",
        pool_address="test-pool",
        dex_name="test DEX",
        observations=[
            {
                "captured_at": NOW,
                "close_usd": 1.0,
                "price_source": "recorded_test_input",
            }
        ],
        scope_note="Test-only; missing values remain null.",
        data_scope="unit-test contract",
        historical_ohlcv=True,
    )
    document = {
        "schema_version": 1,
        "generated_at": NOW.isoformat(),
        "methodology_version": "1.1",
        "network": "solana",
        "source_credit": "Data by CoinGecko API",
        "no_market_value_interpolation": True,
        "replays": [episode],
    }
    outputs = (tmp_path / "collector.json", tmp_path / "web.json")
    monkeypatch.setattr("build_replays.OUTPUT_PATHS", outputs)

    _write_replays(document)

    for output in outputs:
        saved = json.loads(output.read_text(encoding="utf-8"))
        assert saved["no_market_value_interpolation"] is True
        assert saved["replays"][0]["points"][0]["volume_usd"] is None
