import json
import sys
from decimal import Decimal
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "collector" / "src"
sys.path.insert(0, str(SRC))

from coingecko_client import (  # noqa: E402
    parse_authority_flags,
    parse_pool_detail,
    parse_token_prices,
    parse_top10_share,
    sanitize_payload,
)
from collect import liquidity_weighted_dex_price  # noqa: E402
from pyth_client import PythClient, parse_latest_prices  # noqa: E402
from solana_rpc import (  # noqa: E402
    TOKEN_PROGRAM_ID,
    TOKEN_2022_PROGRAM_ID,
    compute_dominance_pct,
    discover_pool_vaults,
    fetch_vault_balances,
    parse_multiple_accounts,
)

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
    assert liquidity_weighted_dex_price(
        [{"price_usd": None, "liquidity_usd": Decimal("12")}]
    ) is None


def test_helius_getmultipleaccounts_fixture_parses_amounts_and_programs() -> None:
    fixture = load_fixture("helius_getmultipleaccounts.json")
    token_accounts = []
    for index, item in enumerate(fixture["result"]["value"], start=1):
        token_accounts.append(
            {
                "pubkey": "1111111111111111111111111111111" + str(index),
                "account": item,
            }
        )
    parsed = parse_multiple_accounts({"result": {"value": token_accounts}})
    assert parsed["11111111111111111111111111111111"]["amount"] == Decimal("123.456789")
    assert parsed["11111111111111111111111111111112"]["amount"] == Decimal("50")
    assert TOKEN_PROGRAM_ID != TOKEN_2022_PROGRAM_ID


def test_helius_vault_discovery_requires_exact_pair_and_persists_mapping(tmp_path: Path) -> None:
    pool_address = "11111111111111111111111111111111"
    vault_a = "So11111111111111111111111111111111111111112"
    vault_b = "SysvarRent111111111111111111111111111111111"
    mint_a = "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"
    mint_b = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        program = body["params"][1]["programId"]
        if program == TOKEN_PROGRAM_ID:
            accounts = [
                {
                    "pubkey": vault_a,
                    "account": {
                        "owner": TOKEN_PROGRAM_ID,
                        "data": {
                            "parsed": {
                                "info": {
                                    "mint": mint_a,
                                    "owner": pool_address,
                                    "tokenAmount": {"amount": "1000000", "decimals": 6},
                                }
                            }
                        },
                    },
                },
                {
                    "pubkey": vault_b,
                    "account": {
                        "owner": TOKEN_PROGRAM_ID,
                        "data": {
                            "parsed": {
                                "info": {
                                    "mint": mint_b,
                                    "owner": pool_address,
                                    "tokenAmount": {"amount": "2000000", "decimals": 6},
                                }
                            }
                        },
                    },
                },
            ]
        else:
            accounts = []
        return httpx.Response(
            200,
            json={"jsonrpc": "2.0", "id": 1, "result": {"value": accounts}},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    mappings, logs = discover_pool_vaults(
        [{"pool_address": pool_address}],
        "https://rpc.invalid",
        pool_tokens={
            pool_address: {
                "base_mint_address": mint_a,
                "quote_mint_address": mint_b,
            }
        },
        client=client,
        output_path=tmp_path / "pool_vaults.json",
    )
    assert mappings[pool_address]["vault_a"] == vault_a
    assert mappings[pool_address]["vault_b"] == vault_b
    assert len(logs) == 2
    assert json.loads((tmp_path / "pool_vaults.json").read_text())["pools"] == mappings
    client.close()


def test_helius_multiple_account_fetch_and_dominance_math() -> None:
    vault_a = "11111111111111111111111111111111"
    vault_b = "11111111111111111111111111111112"
    account_fixture = load_fixture("helius_getmultipleaccounts.json")["result"]["value"]
    response_accounts = []
    for vault, item in zip((vault_a, vault_b), account_fixture, strict=True):
        response_accounts.append({"pubkey": vault, **item})

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"jsonrpc": "2.0", "id": 1, "result": {"value": account_fixture}},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    balances, logs = fetch_vault_balances(
        {
            "pool": {
                "vault_a": vault_a,
                "vault_b": vault_b,
            }
        },
        "https://rpc.invalid",
        client=client,
    )
    assert balances[vault_a]["amount"] == Decimal("123.456789")
    assert balances[vault_b]["amount"] == Decimal("50")
    assert logs[0]["http_status"] == 200
    client.close()

    assert compute_dominance_pct(50, 50, 1, 1) == Decimal("50")
    assert compute_dominance_pct(80, 20, 1, 1) == Decimal("80")
    assert compute_dominance_pct(None, 20, 1, 1) is None


def test_pyth_exponent_scaling_and_age_from_recorded_fixture() -> None:
    fixture = load_fixture("pyth_latest_response.json")
    feed_id = fixture["parsed"][0]["id"]
    parsed = parse_latest_prices(fixture, now_epoch=1796660005)
    assert parsed[feed_id]["oracle_price_usd"] == Decimal("0.99987321")
    assert parsed[feed_id]["oracle_confidence_usd"] == Decimal("0.00008123")
    assert parsed[feed_id]["oracle_age_sec"] == 5


def test_pyth_client_handles_401_and_missing_api_key_without_market_values() -> None:
    fixture = load_fixture("pyth_401.json")

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(fixture["http_status"], json=fixture["payload"])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    pyth = PythClient(
        api_key="fixture-key",
        client=client,
        now_epoch=lambda: 1796660005,
    )
    observations, logs = pyth.fetch_all(
        [{"symbol": "USDT", "pyth_feed_id": "2b89b9dc8fdf9f34709a5b106b472f0f39bb6ca9ce04b0fd7f2e971688e2e53b"}]
    )
    assert observations["USDT"]["oracle_price_usd"] is None
    assert logs[0]["http_status"] == 401
    client.close()

    missing_key = PythClient(api_key="", now_epoch=lambda: 0)
    observations, logs = missing_key.fetch_all(
        [{"symbol": "USDT", "pyth_feed_id": "2b89b9dc8fdf9f34709a5b106b472f0f39bb6ca9ce04b0fd7f2e971688e2e53b"}]
    )
    assert observations["USDT"]["oracle_confidence_usd"] is None
    assert logs[0]["http_status"] is None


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
