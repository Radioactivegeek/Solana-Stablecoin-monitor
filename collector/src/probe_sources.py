"""Probe CoinGecko Onchain, Pyth Hermes, and Helius for the target assets.

The script deliberately refuses to infer canonical mints from ticker symbols
alone. A mint is marked verified only when CoinGecko's coin platform mapping,
Onchain token metadata, and Helius mint-account data agree.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIR = ROOT / "collector" / "tests" / "fixtures" / "probe"
REGISTRY_PATH = ROOT / "collector" / "config" / "registry.json"
REPORT_PATH = ROOT / "collector" / "reports" / "probe_summary.json"
COINGECKO_BASE = "https://pro-api.coingecko.com/api/v3"
PYTH_BASE = "https://hermes.pyth.network"
HELIUS_TIMEOUT = 15.0
NEAR_ZERO_LIQUIDITY_USD = 10_000.0
STABLE_SYMBOLS = {"USDC", "USDT", "PYUSD", "USDS", "USDG", "USDE", "USD1"}
TARGETS = (
    {
        "symbol": "USDC",
        "name": "USD Coin",
        "search": "USDC",
        "coin_names": ["USD Coin", "USDC"],
    },
    {"symbol": "USDT", "name": "Tether", "search": "USDT", "coin_names": ["Tether"]},
    {"symbol": "PYUSD", "name": "PayPal USD", "search": "PYUSD", "coin_names": ["PayPal USD"]},
    {"symbol": "USDS", "name": "Sky Dollar", "search": "USDS", "coin_names": ["Sky Dollar", "USDS"]},
    {"symbol": "USDG", "name": "Global Dollar", "search": "USDG", "coin_names": ["Global Dollar"]},
    {"symbol": "USDe", "name": "Ethena USDe", "search": "USDe", "coin_names": ["Ethena USDe"]},
    {
        "symbol": "USD1",
        "name": "World Liberty Financial USD",
        "search": "USD1",
        "coin_names": ["USD1", "World Liberty Financial USD"],
    },
)
SENSITIVE_HOLDER_KEYS = {
    "address",
    "wallet",
    "wallet_address",
    "owner",
    "owner_address",
    "holder",
    "holder_address",
}


def sanitize(value: Any, *, strip_holder_addresses: bool = False) -> Any:
    """Return JSON-safe payload data with credentials and holder addresses removed."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, child in value.items():
            normalized = str(key).lower()
            if normalized in {"api_key", "authorization", "x-cg-pro-api-key"}:
                continue
            if strip_holder_addresses and normalized in SENSITIVE_HOLDER_KEYS:
                continue
            cleaned[str(key)] = sanitize(
                child, strip_holder_addresses=strip_holder_addresses
            )
        return cleaned
    if isinstance(value, list):
        return [
            sanitize(item, strip_holder_addresses=strip_holder_addresses)
            for item in value
        ]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def save_fixture(
    symbol: str, endpoint: str, status: int | None, payload: Any, *, holders: bool = False
) -> None:
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    sample = {
        "symbol": symbol,
        "endpoint": endpoint,
        "http_status": status,
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "payload": sanitize(payload, strip_holder_addresses=holders),
    }
    if endpoint.startswith("coingecko_"):
        sample["attribution"] = "Data by CoinGecko API"
    path = FIXTURE_DIR / f"{symbol.lower()}_{endpoint}.json"
    path.write_text(json.dumps(sample, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def request_json(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    endpoint: str,
    symbol: str,
    params: Any = None,
    json_body: Any = None,
    headers: dict[str, str] | None = None,
    holders: bool = False,
) -> tuple[int | None, Any]:
    try:
        response = client.request(
            method, url, params=params, json=json_body, headers=headers
        )
        try:
            payload = response.json()
        except ValueError:
            payload = {"error": "non_json_response"}
        if response.status_code >= 400:
            # Provider error bodies may echo submitted values; status alone is enough.
            payload = {"error": "provider_http_error"}
        save_fixture(symbol, endpoint, response.status_code, payload, holders=holders)
        return response.status_code, payload
    except httpx.RequestError as exc:
        payload = {"error": type(exc).__name__}
        save_fixture(symbol, endpoint, None, payload, holders=holders)
        return None, payload


def normalize_symbol(value: Any) -> str:
    return str(value or "").strip().upper()


def choose_coin(search_data: Any, target: dict[str, str]) -> dict[str, Any] | None:
    coins = search_data.get("coins", []) if isinstance(search_data, dict) else []
    expected_names = {name.casefold() for name in target.get("coin_names", [target["name"]])}
    matches = [
        coin
        for coin in coins
        if isinstance(coin, dict)
        and normalize_symbol(coin.get("symbol")) == target["symbol"].upper()
        and str(coin.get("name", "")).casefold() in expected_names
        and isinstance(coin.get("id"), str)
    ]
    return matches[0] if len(matches) == 1 else None


def walk_dicts(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk_dicts(child)


def matching_search_mints(search_data: Any, target: dict[str, str], coin_id: str | None) -> set[str]:
    matches: set[str] = set()
    for item in walk_dicts(search_data):
        if (
            normalize_symbol(item.get("symbol")) == target["symbol"].upper()
            and isinstance(item.get("address"), str)
            and item.get("address")
            and (not coin_id or item.get("coingecko_coin_id") == coin_id)
        ):
            matches.add(item["address"])
    return matches


def data_attributes(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    data = payload.get("data")
    if isinstance(data, dict) and isinstance(data.get("attributes"), dict):
        return data["attributes"]
    return {}


def extract_pool_rows(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        return []
    included = payload.get("included", [])
    included_by_id = {
        item.get("id"): item
        for item in included
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }

    pools: list[dict[str, Any]] = []
    for item in payload["data"]:
        if not isinstance(item, dict) or not isinstance(item.get("attributes"), dict):
            continue
        attrs = item["attributes"]
        relationships = item.get("relationships", {})

        def relation_symbol(relation_name: str) -> str | None:
            relation = relationships.get(relation_name, {})
            relation_data = relation.get("data", {}) if isinstance(relation, dict) else {}
            related = included_by_id.get(relation_data.get("id"), {})
            return (related.get("attributes") or {}).get("symbol")

        dex_relation = relationships.get("dex", {})
        dex_data = dex_relation.get("data", {}) if isinstance(dex_relation, dict) else {}
        dex = included_by_id.get(dex_data.get("id"), {})
        dex_name = (dex.get("attributes") or {}).get("name")
        pools.append(
            {
                "pool_address": attrs.get("address"),
                "name": attrs.get("name"),
                "dex_name": dex_name,
                "base_symbol": (
                    normalize_symbol(relation_symbol("base_token"))
                    if relation_symbol("base_token")
                    else None
                ),
                "quote_symbol": (
                    normalize_symbol(relation_symbol("quote_token"))
                    if relation_symbol("quote_token")
                    else None
                ),
                "liquidity_usd": numeric(attrs.get("reserve_in_usd")),
                "volume_24h_usd": numeric(
                    (attrs.get("volume_usd") or {}).get("h24")
                    if isinstance(attrs.get("volume_usd"), dict)
                    else None
                ),
                "price_usd": numeric(
                    attrs.get("token_price_usd")
                    or attrs.get("base_token_price_usd")
                    or attrs.get("quote_token_price_usd")
                ),
                "source": "coingecko_onchain",
                "is_canary_pool": False,
                "_attributes": attrs,
            }
        )
    return pools


def numeric(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result >= 0 else None


def has_per_token_reserves(pool_payload: Any) -> bool:
    reserve_keys = {
        "base_token_reserve",
        "quote_token_reserve",
        "base_reserve",
        "quote_reserve",
        "base_token_amount",
        "quote_token_amount",
    }
    return any(
        key.lower() in reserve_keys and value is not None
        for obj in walk_dicts(pool_payload)
        for key, value in obj.items()
    )


def ohlcv_depth(payload: Any) -> dict[str, Any]:
    attrs = data_attributes(payload)
    values = attrs.get("ohlcv_list")
    if not isinstance(values, list):
        return {"candles": 0, "observed_span_days": None}
    timestamps = [
        row[0]
        for row in values
        if isinstance(row, list)
        and row
        and isinstance(row[0], (int, float))
        and not isinstance(row[0], bool)
    ]
    span = (max(timestamps) - min(timestamps)) / 86400 if len(timestamps) > 1 else 0.0
    return {"candles": len(timestamps), "observed_span_days": round(span, 3)}


def resolve_authorities(account_payload: Any) -> tuple[bool | None, bool | None, bool]:
    result = account_payload.get("result", {}) if isinstance(account_payload, dict) else {}
    value = result.get("value") if isinstance(result, dict) else None
    if not isinstance(value, dict):
        return None, None, False
    data = value.get("data", {})
    if not isinstance(data, dict):
        return None, None, False
    parsed = data.get("parsed", {}) if isinstance(data, dict) else {}
    info = parsed.get("info", {}) if isinstance(parsed, dict) else {}
    if (
        not isinstance(info, dict)
        or parsed.get("type") != "mint"
        or data.get("program") not in {"spl-token", "spl-token-2022"}
    ):
        return None, None, False
    mint_authority = (
        info.get("mintAuthority") is not None if "mintAuthority" in info else None
    )
    freeze_authority = (
        info.get("freezeAuthority") is not None if "freezeAuthority" in info else None
    )
    return mint_authority, freeze_authority, True


def resolve_pyth_feed(payload: Any, symbol: str) -> str | None:
    if not isinstance(payload, list):
        return None
    suffix = re.compile(rf"(?:^|[.:]){re.escape(symbol.upper())}/USD$", re.IGNORECASE)
    feeds = [
        item.get("id")
        for item in payload
        if isinstance(item, dict)
        and isinstance(item.get("attributes"), dict)
        and suffix.search(str(item["attributes"].get("symbol", "")))
        and isinstance(item.get("id"), str)
    ]
    return feeds[0] if len(feeds) == 1 else None


def extract_pyth_price(payload: Any) -> dict[str, Any] | None:
    parsed = payload.get("parsed") if isinstance(payload, dict) else None
    if not isinstance(parsed, list) or not parsed:
        return None
    price_data = parsed[0].get("price") if isinstance(parsed[0], dict) else None
    if not isinstance(price_data, dict):
        return None
    try:
        exponent = int(price_data["expo"])
        raw_price = int(price_data["price"])
        raw_confidence = int(price_data["conf"])
        publish_time = int(price_data["publish_time"])
    except (KeyError, TypeError, ValueError):
        return None
    scale = 10**exponent
    return {
        "price": raw_price * scale,
        "confidence": raw_confidence * scale,
        "publish_time": publish_time,
    }


def helius_request(
    client: httpx.Client, rpc_url: str, symbol: str, mint: str, method: str
) -> tuple[int | None, Any]:
    params: list[Any] = [mint]
    if method == "getTokenSupply":
        params.append({"commitment": "confirmed"})
    elif method == "getAccountInfo":
        params.append({"encoding": "jsonParsed", "commitment": "confirmed"})
    return request_json(
        client,
        "POST",
        rpc_url,
        endpoint=f"helius_{method.lower()}",
        symbol=symbol,
        json_body={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
    )


def probe_asset(
    target: dict[str, str],
    cg_client: httpx.Client,
    pyth_client: httpx.Client,
    helius_client: httpx.Client,
    rpc_url: str | None,
) -> dict[str, Any]:
    symbol = target["symbol"]
    coin_search_status, coin_search = request_json(
        cg_client,
        "GET",
        f"{COINGECKO_BASE}/search",
        endpoint="coingecko_coin_search",
        symbol=symbol,
        params={"query": target["search"]},
    )
    coin = choose_coin(coin_search, target) if coin_search_status == 200 else None
    coin_id = coin.get("id") if coin else None
    coin_detail_status: int | None = None
    coin_detail: Any = {}
    platform_mint: str | None = None
    if coin_id:
        coin_detail_status, coin_detail = request_json(
            cg_client,
            "GET",
            f"{COINGECKO_BASE}/coins/{quote(coin_id, safe='')}",
            endpoint="coingecko_coin_detail",
            symbol=symbol,
            params={
                "localization": "false",
                "tickers": "false",
                "market_data": "false",
                "community_data": "false",
                "developer_data": "false",
                "sparkline": "false",
            },
        )
        platforms = coin_detail.get("platforms", {}) if isinstance(coin_detail, dict) else {}
        candidate = platforms.get("solana") if isinstance(platforms, dict) else None
        if isinstance(candidate, str) and candidate:
            platform_mint = candidate

    onchain_search_status, onchain_search = request_json(
        cg_client,
        "GET",
        f"{COINGECKO_BASE}/onchain/search/pools",
        endpoint="coingecko_onchain_search",
        symbol=symbol,
        params={
            "query": target["search"],
            "network": "solana",
            "include": "base_token,quote_token,dex",
        },
    )
    search_mints = matching_search_mints(onchain_search, target, coin_id)

    mint = platform_mint
    # A ticker-only match is not enough to assert canonical identity.
    if mint and search_mints and mint not in search_mints:
        mint_identity_conflict = True
    else:
        mint_identity_conflict = False

    result: dict[str, Any] = {
        "symbol": symbol,
        "name": target["name"],
        "mint_address": None,
        "decimals": None,
        "coingecko_id": coin_id,
        "pyth_feed_id": None,
        "mint_authority_active": None,
        "freeze_authority_active": None,
        "is_active": False,
        "mint_verified": False,
        "verification": {
            "coin_search_http_status": coin_search_status,
            "coin_detail_http_status": coin_detail_status,
            "onchain_search_http_status": onchain_search_status,
            "helius_token_supply_http_status": None,
            "helius_account_info_http_status": None,
            "token_info_http_status": None,
            "token_price_http_status": None,
            "top_pools_http_status": None,
            "holders_http_status": None,
            "mint_identity_conflict": mint_identity_conflict,
        },
        "pools": [],
        "pool_reserves_returned_by_coingecko": False,
        "near_zero_verifiable_solana_liquidity": True,
        "liquidity_assessment_threshold_usd": NEAR_ZERO_LIQUIDITY_USD,
        "ohlcv": {"hour": None, "day": None},
        "holders_status": "not_probed",
        "pyth": {"feed_found": False, "latest": None, "http_status": None},
        "coingecko_authority_flags_present": {
            "mint": False,
            "freeze": False,
        },
    }

    if not mint or mint_identity_conflict:
        result["mint_resolution"] = (
            "unresolved_or_ambiguous" if not mint else "CoinGecko source conflict"
        )
    else:
        result["mint_address"] = mint

        token_info_status, token_info = request_json(
            cg_client,
            "GET",
            f"{COINGECKO_BASE}/onchain/networks/solana/tokens/{quote(mint, safe='')}/info",
            endpoint="coingecko_token_info",
            symbol=symbol,
        )
        result["verification"]["token_info_http_status"] = token_info_status
        info_attrs = data_attributes(token_info)
        info_address = info_attrs.get("address")
        info_symbol = normalize_symbol(info_attrs.get("symbol"))
        info_coin_id = info_attrs.get("coingecko_coin_id")
        result["coingecko_authority_flags_present"] = {
            "mint": any(
                key in info_attrs
                for key in ("mint_authority", "mint_authority_active")
            ),
            "freeze": any(
                key in info_attrs
                for key in ("freeze_authority", "freeze_authority_active")
            ),
        }

        price_status, price_payload = request_json(
            cg_client,
            "GET",
            f"{COINGECKO_BASE}/onchain/simple/networks/solana/token_price/{quote(mint, safe='')}",
            endpoint="coingecko_token_price",
            symbol=symbol,
        )
        result["verification"]["token_price_http_status"] = price_status
        result["token_price_usd"] = None
        if isinstance(price_payload, dict):
            prices = (price_payload.get("data") or {}).get("attributes", {}).get(
                "token_prices", {}
            )
            value = prices.get(mint) if isinstance(prices, dict) else None
            try:
                result["token_price_usd"] = float(value) if value is not None else None
            except (TypeError, ValueError):
                result["token_price_usd"] = None

        pool_status, pool_payload = request_json(
            cg_client,
            "GET",
            f"{COINGECKO_BASE}/onchain/networks/solana/tokens/{quote(mint, safe='')}/pools",
            endpoint="coingecko_top_pools",
            symbol=symbol,
            params={"include": "base_token,quote_token,dex", "page": 1},
        )
        result["verification"]["top_pools_http_status"] = pool_status
        pool_rows = extract_pool_rows(pool_payload) if pool_status == 200 else []
        stablecoin_pairs = [
            pool
            for pool in pool_rows
            if pool["base_symbol"] in STABLE_SYMBOLS
            and pool["quote_symbol"] in STABLE_SYMBOLS
        ]
        selected = (stablecoin_pairs or pool_rows)[:3]
        for pool in selected:
            pool["is_canary_pool"] = not result["pools"]
            pool.pop("_attributes", None)
            result["pools"].append(pool)
        result["pool_reserves_returned_by_coingecko"] = has_per_token_reserves(
            pool_payload
        )
        max_liquidity = max(
            (pool["liquidity_usd"] or 0.0 for pool in result["pools"]),
            default=0.0,
        )
        result["near_zero_verifiable_solana_liquidity"] = (
            not result["pools"] or max_liquidity < NEAR_ZERO_LIQUIDITY_USD
        )

        holders_status, _ = request_json(
            cg_client,
            "GET",
            f"{COINGECKO_BASE}/onchain/networks/solana/tokens/{quote(mint, safe='')}/top_holders",
            endpoint="coingecko_top_holders",
            symbol=symbol,
            holders=True,
        )
        result["verification"]["holders_http_status"] = holders_status
        result["holders_status"] = (
            "OK"
            if holders_status == 200
            else "Plan-gated"
            if holders_status in {401, 403}
            else f"HTTP {holders_status}"
            if holders_status is not None
            else "unavailable"
        )

        if selected and selected[0].get("pool_address"):
            pool_address = selected[0]["pool_address"]
            for timeframe, limit in (("hour", 1000), ("day", 1000)):
                ohlcv_status, ohlcv_payload = request_json(
                    cg_client,
                    "GET",
                    f"{COINGECKO_BASE}/onchain/networks/solana/pools/{quote(pool_address, safe='')}/ohlcv/{timeframe}",
                    endpoint=f"coingecko_ohlcv_{timeframe}",
                    symbol=symbol,
                    params={"aggregate": 1, "limit": limit, "currency": "usd"},
                )
                result["ohlcv"][timeframe] = {
                    "http_status": ohlcv_status,
                    **(ohlcv_depth(ohlcv_payload) if ohlcv_status == 200 else {
                        "candles": 0,
                        "observed_span_days": None,
                    }),
                }

        token_supply_status: int | None = None
        account_info_status: int | None = None
        supply_payload: Any = {}
        account_payload: Any = {}
        if rpc_url:
            token_supply_status, supply_payload = helius_request(
                helius_client, rpc_url, symbol, mint, "getTokenSupply"
            )
            account_info_status, account_payload = helius_request(
                helius_client, rpc_url, symbol, mint, "getAccountInfo"
            )
        result["verification"]["helius_token_supply_http_status"] = token_supply_status
        result["verification"]["helius_account_info_http_status"] = account_info_status
        supply_value = (
            ((supply_payload.get("result") or {}).get("value") or {})
            if isinstance(supply_payload, dict)
            else {}
        )
        supply_decimals = supply_value.get("decimals")
        info_decimals = info_attrs.get("decimals")
        account_mint_authority, account_freeze_authority, parsed_mint = (
            resolve_authorities(account_payload)
        )
        result["mint_authority_active"] = account_mint_authority
        result["freeze_authority_active"] = account_freeze_authority
        try:
            supply_decimals_int = int(supply_decimals)
        except (TypeError, ValueError):
            supply_decimals_int = None
        try:
            info_decimals_int = int(info_decimals)
        except (TypeError, ValueError):
            info_decimals_int = None
        result["decimals"] = (
            supply_decimals_int
            if supply_decimals_int is not None
            and supply_decimals_int == info_decimals_int
            else info_decimals_int
        )
        mint_verified = (
            coin_id is not None
            and platform_mint == mint
            and (not search_mints or mint in search_mints)
            and token_info_status == 200
            and info_address == mint
            and info_symbol == symbol.upper()
            and (info_coin_id in {None, coin_id})
            and token_supply_status == 200
            and account_info_status == 200
            and parsed_mint
            and supply_decimals_int is not None
            and supply_decimals_int == info_decimals_int
        )
        result["mint_verified"] = bool(mint_verified)
        result["is_active"] = bool(mint_verified)
        result["mint_resolution"] = (
            "verified_against_coingecko_coin_mapping_and_helius"
            if mint_verified
            else "candidate_unverified"
        )

    pyth_status, pyth_feeds = request_json(
        pyth_client,
        "GET",
        f"{PYTH_BASE}/v2/price_feeds",
        endpoint="pyth_price_feeds_search",
        symbol=symbol,
        params={"query": symbol},
    )
    pyth_id = resolve_pyth_feed(pyth_feeds, symbol) if pyth_status == 200 else None
    result["pyth"]["http_status"] = pyth_status
    result["pyth"]["feed_found"] = pyth_id is not None
    result["pyth"]["feed_id"] = pyth_id
    result["pyth_feed_id"] = pyth_id
    if pyth_id:
        if pyth_client.headers.get("Authorization"):
            latest_status, latest_payload = request_json(
                pyth_client,
                "GET",
                f"{PYTH_BASE}/v2/updates/price/latest",
                endpoint="pyth_latest_price",
                symbol=symbol,
                params=[("ids[]", pyth_id), ("parsed", "true")],
            )
            result["pyth"]["latest_http_status"] = latest_status
            result["pyth"]["latest"] = (
                extract_pyth_price(latest_payload) if latest_status == 200 else None
            )
        else:
            result["pyth"]["latest_error"] = "PYTH_API_KEY_missing"
            save_fixture(
                symbol,
                "pyth_latest_price",
                None,
                {"error": "PYTH_API_KEY_missing"},
            )

    return result


def registry_document(results: list[dict[str, Any]]) -> dict[str, Any]:
    assets = []
    for result in results:
        pools = [
            {
                key: value
                for key, value in pool.items()
                if key
                in {
                    "pool_address",
                    "dex_name",
                    "base_symbol",
                    "quote_symbol",
                    "liquidity_usd",
                    "volume_24h_usd",
                    "price_usd",
                    "source",
                    "is_canary_pool",
                }
            }
            for pool in result["pools"]
        ]
        assets.append(
            {
                "symbol": result["symbol"],
                "name": result["name"],
                "mint_address": result["mint_address"] if result["mint_verified"] else None,
                "decimals": result["decimals"] if result["mint_verified"] else None,
                "coingecko_id": result["coingecko_id"],
                "pyth_feed_id": result["pyth_feed_id"],
                "mint_authority_active": result["mint_authority_active"],
                "freeze_authority_active": result["freeze_authority_active"],
                "is_active": result["is_active"],
                "mint_verified": result["mint_verified"],
                "pools": pools if result["mint_verified"] else [],
                "pool_reserves_returned_by_coingecko": result[
                    "pool_reserves_returned_by_coingecko"
                ],
                "near_zero_verifiable_solana_liquidity": result[
                    "near_zero_verifiable_solana_liquidity"
                ],
            }
        )
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "network": "solana",
        "source": "live_probe",
        "attribution": "Data by CoinGecko API",
        "assets": assets,
    }


def main() -> int:
    load_dotenv(ROOT / ".env", override=False)
    coingecko_key = os.environ.get("COINGECKO_API_KEY", "").strip()
    pyth_key = os.environ.get("PYTH_API_KEY", "").strip()
    rpc_url = os.environ.get("SOLANA_RPC_URL", "").strip() or None
    if not coingecko_key:
        print(
            "Warning: COINGECKO_API_KEY is missing; CoinGecko Pro requests will be unauthenticated.",
            file=sys.stderr,
        )

    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    with (
        httpx.Client(
            timeout=httpx.Timeout(20.0, connect=10.0),
            headers={"x-cg-pro-api-key": coingecko_key} if coingecko_key else {},
        ) as cg_client,
        httpx.Client(
            timeout=httpx.Timeout(20.0, connect=10.0),
            headers={"Authorization": f"Bearer {pyth_key}"} if pyth_key else {},
        ) as pyth_client,
        httpx.Client(timeout=httpx.Timeout(HELIUS_TIMEOUT, connect=10.0)) as helius_client,
    ):
        results = [
            probe_asset(target, cg_client, pyth_client, helius_client, rpc_url)
            for target in TARGETS
        ]

    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    document = registry_document(results)
    REGISTRY_PATH.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    REPORT_PATH.write_text(
        json.dumps(
            {
                "generated_at": document["generated_at"],
                "attribution": "Data by CoinGecko API",
                "assets": results,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    print("| Symbol | Mint verified | Top pool DEX / liquidity USD | Per-token reserves | Holders | OHLCV history | Pyth feed |")
    print("|---|---:|---|---:|---|---|---:|")
    for result in results:
        pools = result["pools"]
        top_pool = pools[0] if pools else {}
        dex_liquidity = (
            f"{top_pool.get('dex_name') or 'Unknown'} / "
            f"{top_pool.get('liquidity_usd') if top_pool.get('liquidity_usd') is not None else 'Unknown'}"
        )
        hour = result["ohlcv"].get("hour")
        day = result["ohlcv"].get("day")
        depth = (
            f"hour {hour['observed_span_days']}d/{hour['candles']} candles; "
            f"day {day['observed_span_days']}d/{day['candles']} candles"
            if hour and day
            else "not probed"
        )
        print(
            f"| {result['symbol']} | {'Y' if result['mint_verified'] else 'N'} | "
            f"{dex_liquidity} | "
            f"{'Y' if result['pool_reserves_returned_by_coingecko'] else 'N'} | "
            f"{result['holders_status']} | {depth} | "
            f"{'Y' if result['pyth']['feed_found'] else 'N'} |"
        )

    if not rpc_url:
        print("Warning: SOLANA_RPC_URL is missing; mints cannot be fully verified and remain inactive.")
    if not coingecko_key:
        print("Warning: CoinGecko Pro endpoint access was not authenticated.")
    if not pyth_key:
        print(
            "Warning: PYTH_API_KEY is missing; Hermes feed discovery may work, "
            "but latest-price requests require authentication."
        )
    if any(not result["mint_verified"] for result in results):
        print("Warning: one or more mints are unresolved/unverified and remain inactive.")
    if any(result["near_zero_verifiable_solana_liquidity"] for result in results):
        low_liquidity = [
            result["symbol"]
            for result in results
            if result["near_zero_verifiable_solana_liquidity"]
        ]
        print(
            "Near-zero/unavailable liquidity (< $10,000 in returned top pools): "
            + ", ".join(low_liquidity)
        )
    print(f"Sanitized fixtures: {FIXTURE_DIR.relative_to(ROOT)}")
    print(f"Registry: {REGISTRY_PATH.relative_to(ROOT)}")
    print(f"Probe report: {REPORT_PATH.relative_to(ROOT)}")
    return 2 if not coingecko_key else 0


if __name__ == "__main__":
    raise SystemExit(main())
