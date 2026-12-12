import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "collector" / "src"
sys.path.insert(0, str(SRC))

from coingecko_client import (  # noqa: E402
    classify_holder,
    parse_authority_flags,
    parse_pool_detail,
    parse_pool_ohlcv_minute,
    parse_token_prices,
    parse_tokens_multi,
    parse_top10_share,
    parse_top_holders,
    sanitize_payload,
)
from collect import liquidity_weighted_dex_price  # noqa: E402

FIXTURES = ROOT / "collector" / "tests" / "fixtures" / "probe"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_coingecko_price_and_authority_fields_parse_recorded_fixtures() -> None:
    price = load_fixture("usdt_coingecko_token_price.json")["payload"]
    info = load_fixture("usdt_coingecko_token_info.json")["payload"]
    mint = "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"
    assert parse_token_prices(price)[mint] == Decimal(
        "0.9973609421593703109058870501405047806630592"
    )
    assert parse_authority_flags(info) == {
        "mint_authority_active": True,
        "freeze_authority_active": True,
    }


def test_coingecko_holder_share_is_summed_and_addresses_are_sanitized() -> None:
    fixture = load_fixture("usdt_coingecko_top_holders.json")["payload"]
    share, sanitized = parse_top10_share(fixture)
    assert share == Decimal("61.4721")
    assert sanitized is not None
    assert len(sanitized["top10_percentages"]) == 10
    fixture["data"]["attributes"]["holders"][0]["address"] = (
        "11111111111111111111111111111111"
    )
    redacted = sanitize_payload(fixture, strip_holder_addresses=True)
    assert "address" not in redacted["data"]["attributes"]["holders"][0]


def test_coingecko_pool_parser_uses_related_mints_and_keeps_nulls() -> None:
    fixture = load_fixture("usdt_coingecko_top_pools.json")["payload"]
    first = fixture["data"][0]
    detail = {
        "data": first,
        "included": fixture.get("included", []),
    }
    pool = parse_pool_detail(detail, first["attributes"]["address"])
    assert pool is not None
    assert pool["base_mint_address"] == "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"
    assert pool["base_price_usd"] == Decimal("0.9976497935")
    assert pool["liquidity_usd"] == Decimal("1088100.9735")
    assert pool["sells_m5"] >= 0
    assert "volume_m5_usd" in pool


def test_tokens_multi_parser_maps_symbols_prices_and_top_pools() -> None:
    payload = load_fixture("cg_tokens_multi_contract.json")
    tokens = parse_tokens_multi(payload)

    assert set(tokens) == {"USDC", "PYUSD"}
    assert tokens["USDC"]["mint_address"] == "MINT_USDC"
    assert tokens["USDC"]["price_usd"] == Decimal("0.9982556857")
    assert tokens["USDC"]["total_reserve_in_usd"] == Decimal("297125051.223083")
    assert tokens["PYUSD"]["top_pool_addresses"] == ["POOL_STABLE"]
    assert tokens["PYUSD"]["fdv_usd"] is None


def test_top_holder_parser_separates_exchange_and_wallet_share() -> None:
    payload = load_fixture("cg_top_holders_contract.json")
    parsed = parse_top_holders(payload)

    assert parsed is not None
    assert parsed["holder_count"] == 4
    assert parsed["non_exchange_top10_pct"] == pytest.approx(10.2454)
    assert parsed["exchange_share_pct"] == pytest.approx(24.223)
    assert [holder["holder_type"] for holder in parsed["top_holders"]] == [
        "exchange",
        "wallet",
        "exchange",
        "wallet",
    ]
    assert "address" not in parsed["top_holders"][0]
    assert classify_holder("Raydium AMM") == "exchange"
    assert classify_holder(None) == "wallet"


def test_minute_ohlcv_parser_sorts_and_drops_invalid_candles() -> None:
    payload = load_fixture("cg_pool_ohlcv_minute_contract.json")
    candles = parse_pool_ohlcv_minute(payload)

    assert len(candles) == 3
    assert candles[0]["timestamp"] < candles[-1]["timestamp"]
    assert candles[-1]["close"] == pytest.approx(0.9984524103906104)
    assert candles[1]["volume"] == pytest.approx(35985.39090850552)


def test_missing_coingecko_fields_remain_none() -> None:
    assert parse_token_prices({"data": {"attributes": {}}}) == {}
    assert parse_authority_flags({}) == {
        "mint_authority_active": None,
        "freeze_authority_active": None,
    }
    assert parse_top10_share({"data": {"attributes": {"holders": [{"rank": 1}]}}}) == (
        None,
        None,
    )
    assert parse_top_holders({"data": {"attributes": {"holders": []}}}) is None
    assert parse_pool_ohlcv_minute({"data": {"attributes": {"ohlcv_list": []}}}) == []
    assert liquidity_weighted_dex_price(
        [{"price_usd": None, "liquidity_usd": Decimal("12")}]
    ) is None


def test_liquidity_weighted_dex_price_ignores_missing_or_zero_liquidity() -> None:
    result = liquidity_weighted_dex_price(
        [
            {"price_usd": Decimal("1.1"), "liquidity_usd": Decimal("1")},
            {"price_usd": Decimal("0.9"), "liquidity_usd": Decimal("3")},
            {"price_usd": None, "liquidity_usd": Decimal("100")},
            {"price_usd": Decimal("1"), "liquidity_usd": Decimal("0")},
        ]
    )
    assert result == Decimal("0.95")
