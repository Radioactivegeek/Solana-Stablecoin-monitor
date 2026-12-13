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
    rolling_volatility_pct,
    run_replay,
)

FIXTURE_PATH = ROOT / "tests" / "fixtures" / "replays" / "ohlcv_parser_contract.json"
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
DEPTH_BASELINE = {
    "1": 150_000.0,
    "2": 300_000.0,
    "5": 750_000.0,
    "liquidity_usd": 3_000_000.0,
}


def test_ohlcv_parser_preserves_null_volume_and_rejects_invalid_candles() -> None:
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    observations = parse_ohlcv_payload(fixture["payload"])

    assert len(observations) == 3
    assert observations[1]["volume_usd"] is None
    assert observations[0]["close_usd"] == pytest.approx(1.001)
    assert observations[0]["captured_at"] < observations[-1]["captured_at"]


def test_rolling_volatility_is_null_without_prior_observation() -> None:
    observations = [
        {"close_usd": 1.0},
        {"close_usd": 1.002},
        {"close_usd": 1.001},
    ]
    values = rolling_volatility_pct(observations)
    assert values[0] is None
    assert values[1] == pytest.approx(0.2)
    assert values[2] == pytest.approx(0.1581, abs=0.001)


def test_aggregate_score_alert_reason_falls_back_to_threshold() -> None:
    signal_json = {
        "signals": {
            "peg_stability": {"available": True, "tier": "Normal"},
            "exit_depth": {"available": True, "tier": "Normal"},
        }
    }
    assert _alert_reason(signal_json) == "aggregate health score threshold"


def test_historical_replay_scores_peg_and_exit_depth_numerically() -> None:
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
        symbol="USDe",
        name="Ethena USDe",
        source="unit-test input only",
        pool_address="test-pool",
        dex_name="test DEX",
        observations=observations,
        scope_note="Test-only input; no historical market values are persisted.",
        data_scope="unit-test contract",
        historical_ohlcv=True,
        exit_depth_baseline=DEPTH_BASELINE,
    )

    first = replay["points"][0]
    assert first["status"] == "Watch"
    assert isinstance(first["peg_health_score"], float)
    signals = first["signal_scores_json"]["signals"]
    assert signals["peg_stability"]["available"] is True
    assert signals["exit_depth"]["available"] is True
    assert signals["liquidity_health"]["available"] is True
    assert signals["holder_risk"]["available"] is False
    assert signals["sell_pressure"]["available"] is True
    assert first["protocol_parameters"]["recommended_supply_cap_usd"] == pytest.approx(
        signals["exit_depth"]["raw"]["exit_depth_2pct_usd"] * 5, rel=0.01
    )
    assert "no market values" in replay["caveats"][3]
    assert replay["methodology_version"] == "2.0"


def test_live_replay_uses_production_persistence_and_cooldown_alert_rules() -> None:
    base_inputs = {
        "volatility_24h_pct": 0.1,
        "total_stable_liquidity_usd": 50_000_000.0,
        "active_pool_count": 2,
        "pool_count_delta_24h": 0,
        "reserve_decay_24h_pct": 0.0,
        "volume_24h_usd": 2_000_000.0,
        "volume_m5_usd": 4_000.0,
        "buys_m5": 20,
        "sells_m5": 20,
        "buyers_m5": 10,
        "sellers_m5": 10,
        "price_change_m5_pct": 0.0,
        "non_exchange_top10_pct": 96.0,
        "exchange_share_pct": 70.0,
        "holder_churn_24h_pct": 0.0,
        "dispersion_bps": 5.0,
        "pool_prices_within_15bps_pct": 1.0,
    }
    observations = [
        {
            "captured_at": NOW + timedelta(minutes=15 * index),
            "close_usd": close,
            "_score_inputs": {**base_inputs, "dex_price_usd": close},
        }
        for index, close in enumerate((1.0, 1.012, 1.012))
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
        "Normal",
        "Warning",
        "Warning",
    ]
    # The two-reading persistence rule emits one escalation event and the
    # repeated Critical candle must not create a duplicate.
    assert replay["total_alerts_fired"] == 1
    assert replay["alerts"][0]["triggered_at"] == (
        NOW + timedelta(minutes=30)
    ).isoformat().replace("+00:00", "Z")
    assert replay["alerts"][0]["consecutive_breaches"] == 2
    assert replay["alerts"][0]["previous_status"] == "Normal"
    assert replay["alerts"][0]["suggested_max_ltv_pct"] == 60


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
        exit_depth_baseline=DEPTH_BASELINE,
    )
    document = {
        "schema_version": 1,
        "generated_at": NOW.isoformat(),
        "methodology_version": "2.0",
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
