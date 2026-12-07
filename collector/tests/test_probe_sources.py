import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from collector.src.probe_sources import (  # noqa: E402
    extract_pool_rows,
    ohlcv_depth,
    resolve_authorities,
    resolve_pyth_feed,
)

FIXTURES = ROOT / "collector" / "tests" / "fixtures" / "probe"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_pyth_feed_search_fixture_resolves_usdt_feed_id() -> None:
    fixture = load_fixture("usdt_pyth_price_feeds_search.json")
    assert fixture["http_status"] == 200
    feed_id = resolve_pyth_feed(fixture["payload"], "USDT")
    assert isinstance(feed_id, str)
    assert len(feed_id) == 64


def test_helius_mint_fixture_exposes_authority_state() -> None:
    fixture = load_fixture("usdt_helius_getaccountinfo.json")
    assert fixture["http_status"] == 200
    mint_active, freeze_active, is_parsed_mint = resolve_authorities(
        fixture["payload"]
    )
    assert is_parsed_mint is True
    assert isinstance(mint_active, bool)
    assert isinstance(freeze_active, bool)


def test_recorded_hourly_ohlcv_fixture_has_observed_depth() -> None:
    fixture = load_fixture("usdt_coingecko_ohlcv_hour.json")
    assert fixture["http_status"] == 200
    depth = ohlcv_depth(fixture["payload"])
    assert depth["candles"] > 0
    assert depth["observed_span_days"] is not None
    assert depth["observed_span_days"] > 0


def test_recorded_top_pools_fixture_preserves_provider_fields() -> None:
    fixture = load_fixture("usdt_coingecko_top_pools.json")
    assert fixture["http_status"] == 200
    pools = extract_pool_rows(fixture["payload"])
    assert pools
    assert all(pool["pool_address"] for pool in pools)
    assert all(pool["source"] == "coingecko_onchain" for pool in pools)


def test_holder_fixture_does_not_persist_holder_addresses() -> None:
    fixture = load_fixture("usdt_coingecko_top_holders.json")
    assert fixture["http_status"] == 200

    def contains_address_field(value: object) -> bool:
        if isinstance(value, dict):
            return any(
                key.lower() in {"address", "wallet", "wallet_address", "owner", "holder"}
                or contains_address_field(child)
                for key, child in value.items()
            )
        if isinstance(value, list):
            return any(contains_address_field(child) for child in value)
        return False

    assert not contains_address_field(fixture["payload"])
