"""CoinGecko Onchain client with bounded retries and sanitized audit records."""

from __future__ import annotations

import logging
import random
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Callable
from urllib.parse import quote

import httpx

BASE_URL = "https://pro-api.coingecko.com/api/v3"
ATTRIBUTION = "Data by CoinGecko API"
POOLS_MULTI_BATCH = 20
STABLE_USD_SYMBOLS = frozenset(
    {"USDC", "USDT", "PYUSD", "USDS", "USDG", "USDE", "USD1", "DAI", "FDUSD"}
)
EXCHANGE_LABEL_PATTERNS = (
    "binance",
    "coinbase",
    "kraken",
    "bybit",
    "okx",
    "kucoin",
    "gate",
    "raydium",
    "orca",
    "meteora",
    "kamino",
    "jupiter",
    "drift",
    "marginfi",
    "solend",
    "save",
    "vault",
    "pool",
    "amm",
    "liquidity",
)
HOLDER_ADDRESS_KEYS = {
    "address",
    "holder",
    "holder_address",
    "owner",
    "owner_address",
    "wallet",
    "wallet_address",
}
logger = logging.getLogger(__name__)


def parse_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return result if result.is_finite() else None


def sanitize_payload(value: Any, *, strip_holder_addresses: bool = False) -> Any:
    if isinstance(value, dict):
        output = {}
        for key, child in value.items():
            lowered = str(key).lower()
            if lowered in {
                "api_key",
                "authorization",
                "x-cg-pro-api-key",
                "access_token",
            }:
                continue
            if strip_holder_addresses and lowered in HOLDER_ADDRESS_KEYS:
                continue
            output[str(key)] = sanitize_payload(
                child, strip_holder_addresses=strip_holder_addresses
            )
        return output
    if isinstance(value, list):
        return [
            sanitize_payload(item, strip_holder_addresses=strip_holder_addresses)
            for item in value
        ]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def parse_token_prices(payload: Any) -> dict[str, Decimal | None]:
    attributes = (
        payload.get("data", {}).get("attributes", {})
        if isinstance(payload, dict)
        else {}
    )
    prices = attributes.get("token_prices", {}) if isinstance(attributes, dict) else {}
    if not isinstance(prices, dict):
        return {}
    return {str(mint): parse_decimal(price) for mint, price in prices.items()}


def parse_authority_flags(payload: Any) -> dict[str, bool | None]:
    attributes = (
        payload.get("data", {}).get("attributes", {})
        if isinstance(payload, dict)
        else {}
    )
    if not isinstance(attributes, dict):
        return {"mint_authority_active": None, "freeze_authority_active": None}

    def active(active_key: str, authority_key: str) -> bool | None:
        if active_key in attributes and isinstance(attributes[active_key], bool):
            return attributes[active_key]
        if authority_key in attributes:
            value = attributes[authority_key]
            if isinstance(value, bool):
                return value
            if isinstance(value, str):
                normalized = value.strip().lower()
                if normalized in {"yes", "true", "active"}:
                    return True
                if normalized in {"no", "false", "inactive", ""}:
                    return False
            if value is None:
                return None
        return None

    return {
        "mint_authority_active": active("mint_authority_active", "mint_authority"),
        "freeze_authority_active": active("freeze_authority_active", "freeze_authority"),
    }


def parse_top10_share(payload: Any) -> tuple[Decimal | None, dict[str, Any] | None]:
    attributes = (
        payload.get("data", {}).get("attributes", {})
        if isinstance(payload, dict)
        else {}
    )
    holders = attributes.get("holders") if isinstance(attributes, dict) else None
    if not isinstance(holders, list) or not holders:
        return None, None

    top_ten = holders[:10]
    percentages: list[Decimal] = []
    for holder in top_ten:
        if not isinstance(holder, dict) or "percentage" not in holder:
            return None, None
        percentage = parse_decimal(holder.get("percentage"))
        if percentage is None or percentage < 0:
            return None, None
        percentages.append(percentage)
    if sum(percentages) > Decimal("100"):
        return None, None

    sanitized = {
        "top10_percentages": [str(value) for value in percentages],
        "last_updated_at": attributes.get("last_updated_at"),
    }
    return sum(percentages), sanitized


def _included_attributes(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    included = payload.get("included", [])
    if not isinstance(included, list):
        return {}
    return {
        item["id"]: item.get("attributes", {})
        for item in included
        if isinstance(item, dict)
        and isinstance(item.get("id"), str)
        and isinstance(item.get("attributes"), dict)
    }


def _parse_pool_item(
    data: Any, included: dict[str, dict[str, Any]]
) -> dict[str, Any] | None:
    if not isinstance(data, dict) or not isinstance(data.get("attributes"), dict):
        return None
    attributes = data["attributes"]
    address = attributes.get("address")
    if not isinstance(address, str) or not address:
        return None
    relationships = data.get("relationships", {})
    if not isinstance(relationships, dict):
        relationships = {}

    def token_info(side: str) -> dict[str, Any]:
        relationship = relationships.get(f"{side}_token", {})
        related = relationship.get("data", {}) if isinstance(relationship, dict) else {}
        related_id = related.get("id") if isinstance(related, dict) else None
        token = included.get(related_id, {})
        return {
            "address": token.get("address"),
            "symbol": str(token.get("symbol")).upper()
            if token.get("symbol") is not None
            else None,
            "decimals": token.get("decimals"),
        }

    volume = attributes.get("volume_usd")
    volume_24h = volume.get("h24") if isinstance(volume, dict) else None
    volume_m5 = volume.get("m5") if isinstance(volume, dict) else None
    price_change = attributes.get("price_change_percentage")
    price_change_m5 = price_change.get("m5") if isinstance(price_change, dict) else None
    transactions = attributes.get("transactions")
    tx_m5 = transactions.get("m5") if isinstance(transactions, dict) else None
    tx_m5 = tx_m5 if isinstance(tx_m5, dict) else {}
    dex_relation = relationships.get("dex", {})
    dex_data = dex_relation.get("data", {}) if isinstance(dex_relation, dict) else {}
    dex_attrs = included.get(dex_data.get("id"), {}) if isinstance(dex_data, dict) else {}
    base = token_info("base")
    quote_token = token_info("quote")
    return {
        "pool_address": address,
        "pool_name": attributes.get("name") or attributes.get("pool_name"),
        "dex_name": dex_attrs.get("name"),
        "base_mint_address": base["address"],
        "base_symbol": base["symbol"],
        "base_decimals": base["decimals"],
        "quote_mint_address": quote_token["address"],
        "quote_symbol": quote_token["symbol"],
        "quote_decimals": quote_token["decimals"],
        "base_price_usd": parse_decimal(attributes.get("base_token_price_usd")),
        "quote_price_usd": parse_decimal(attributes.get("quote_token_price_usd")),
        "token_price_usd": parse_decimal(attributes.get("token_price_usd")),
        "liquidity_usd": parse_decimal(attributes.get("reserve_in_usd")),
        "volume_24h_usd": parse_decimal(volume_24h),
        "volume_m5_usd": parse_decimal(volume_m5),
        "price_change_m5_pct": parse_decimal(price_change_m5),
        "buys_m5": int(tx_m5.get("buys") or 0),
        "sells_m5": int(tx_m5.get("sells") or 0),
        "buyers_m5": int(tx_m5.get("buyers") or 0),
        "sellers_m5": int(tx_m5.get("sellers") or 0),
        "source": "coingecko_onchain",
        "attribution": ATTRIBUTION,
    }


def parse_pool_detail(payload: Any, expected_pool_address: str) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    parsed = _parse_pool_item(payload.get("data"), _included_attributes(payload))
    if parsed is None or parsed["pool_address"] != expected_pool_address:
        return None
    return parsed


def parse_pools_multi(payload: Any) -> dict[str, dict[str, Any]]:
    """Parse the batch pools endpoint (``data`` is a list) keyed by pool address."""
    if not isinstance(payload, dict):
        return {}
    data = payload.get("data")
    items = data if isinstance(data, list) else [data] if isinstance(data, dict) else []
    included = _included_attributes(payload)
    result: dict[str, dict[str, Any]] = {}
    for item in items:
        parsed = _parse_pool_item(item, included)
        if parsed is not None:
            result[parsed["pool_address"]] = parsed
    return result


def parse_tokens_multi(payload: Any) -> dict[str, dict[str, Any]]:
    """Parse the batch tokens endpoint keyed by upper-case token symbol."""
    if not isinstance(payload, dict):
        return {}
    data = payload.get("data")
    items = data if isinstance(data, list) else [data] if isinstance(data, dict) else []
    result: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("attributes"), dict):
            continue
        attributes = item["attributes"]
        symbol = attributes.get("symbol")
        mint = attributes.get("address")
        if not isinstance(symbol, str) or not isinstance(mint, str):
            continue
        volume = attributes.get("volume_usd")
        relationships = item.get("relationships")
        top_pools = []
        if isinstance(relationships, dict):
            relation = relationships.get("top_pools")
            entries = relation.get("data") if isinstance(relation, dict) else None
            if isinstance(entries, list):
                top_pools = [
                    entry["id"].split("_", 1)[1]
                    for entry in entries
                    if isinstance(entry, dict)
                    and isinstance(entry.get("id"), str)
                    and "_" in entry["id"]
                ]
        result[symbol.upper()] = {
            "symbol": symbol.upper(),
            "name": attributes.get("name"),
            "mint_address": mint,
            "decimals": attributes.get("decimals"),
            "coingecko_coin_id": attributes.get("coingecko_coin_id"),
            "price_usd": parse_decimal(attributes.get("price_usd")),
            "total_reserve_in_usd": parse_decimal(
                attributes.get("total_reserve_in_usd")
            ),
            "market_cap_usd": parse_decimal(attributes.get("market_cap_usd")),
            "fdv_usd": parse_decimal(attributes.get("fdv_usd")),
            "volume_24h_usd": parse_decimal(
                volume.get("h24") if isinstance(volume, dict) else None
            ),
            "top_pool_addresses": top_pools,
        }
    return result


def classify_holder(label: Any) -> str:
    """Classify a holder label as an exchange/protocol venue or a plain wallet."""
    if not isinstance(label, str) or not label.strip():
        return "wallet"
    lowered = label.lower()
    return "exchange" if any(token in lowered for token in EXCHANGE_LABEL_PATTERNS) else "wallet"


def parse_top_holders(payload: Any) -> dict[str, Any] | None:
    """Classify top holders without persisting holder wallet addresses."""
    attributes = (
        payload.get("data", {}).get("attributes", {})
        if isinstance(payload, dict)
        else {}
    )
    holders = attributes.get("holders") if isinstance(attributes, dict) else None
    if not isinstance(holders, list) or not holders:
        return None

    percentages: list[Decimal] = []
    classified: list[dict[str, Any]] = []
    for index, holder in enumerate(holders):
        if not isinstance(holder, dict):
            return None
        percentage = parse_decimal(holder.get("percentage"))
        if percentage is None or percentage < 0:
            return None
        kind = classify_holder(holder.get("label") or holder.get("wallet_tag"))
        percentages.append(percentage)
        if index < 10:
            classified.append(
                {
                    "rank": int(holder.get("rank") or index + 1),
                    "label": holder.get("label") if isinstance(holder.get("label"), str) else None,
                    "percentage": str(percentage),
                    "holder_type": kind,
                }
            )
    if sum(percentages) > Decimal("100"):
        return None

    top_ten = percentages[:10]
    exchange_share = sum(
        percentage
        for percentage, holder in zip(percentages, holders)
        if classify_holder(holder.get("label") or holder.get("wallet_tag"))
        == "exchange"
    )
    non_exchange_top10 = sum(
        percentage
        for percentage, holder in zip(percentages[:10], holders[:10])
        if classify_holder(holder.get("label") or holder.get("wallet_tag"))
        == "wallet"
    )
    return {
        "holder_count": len(percentages),
        "non_exchange_top10_pct": float(non_exchange_top10),
        "exchange_share_pct": float(exchange_share),
        "top10_share_pct": float(sum(top_ten)),
        "holders_count": len(percentages),
        "top_holders": classified,
        "last_updated_at": attributes.get("last_updated_at"),
    }


def parse_pool_ohlcv_minute(payload: Any) -> list[dict[str, Any]]:
    """Parse minute candles into ascending timestamp order without filling gaps."""
    data = payload.get("data") if isinstance(payload, dict) else None
    attributes = data.get("attributes") if isinstance(data, dict) else None
    raw_candles = attributes.get("ohlcv_list") if isinstance(attributes, dict) else None
    if not isinstance(raw_candles, list):
        return []
    candles: list[dict[str, Any]] = []
    for candle in raw_candles:
        if not isinstance(candle, (list, tuple)) or len(candle) < 6:
            continue
        try:
            timestamp = datetime.fromtimestamp(int(candle[0]), tz=timezone.utc)
        except (TypeError, ValueError, OverflowError, OSError):
            continue
        open_usd, high_usd, low_usd, close_usd = (
            parse_decimal(value) for value in candle[1:5]
        )
        if any(
            value is None or value <= 0
            for value in (open_usd, high_usd, low_usd, close_usd)
        ):
            continue
        candles.append(
            {
                "timestamp": timestamp,
                "open": float(open_usd),
                "high": float(high_usd),
                "low": float(low_usd),
                "close": float(close_usd),
                "volume": float(parse_decimal(candle[5]) or 0),
            }
        )
    candles.sort(key=lambda item: item["timestamp"])
    return candles


class CoinGeckoClient:
    def __init__(
        self,
        api_key: str | None,
        *,
        client: httpx.Client | None = None,
        timeout: float = 15.0,
        retries: int = 2,
        backoff_seconds: float = 0.4,
        sleep: Callable[[float], None] = time.sleep,
        random_value: Callable[[], float] = random.random,
    ) -> None:
        self._client = client or httpx.Client(
            timeout=httpx.Timeout(timeout, connect=min(timeout, 8.0))
        )
        self._owns_client = client is None
        self._headers = (
            {"x-cg-pro-api-key": api_key.strip()} if api_key and api_key.strip() else {}
        )
        self._retries = max(0, retries)
        self._backoff_seconds = max(0.0, backoff_seconds)
        self._sleep = sleep
        self._random_value = random_value

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "CoinGeckoClient":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def _retry_delay(self, attempt: int, response: httpx.Response | None) -> float:
        if response is not None:
            retry_after = response.headers.get("Retry-After")
            if retry_after:
                try:
                    return min(30.0, max(0.0, float(retry_after)))
                except ValueError:
                    pass
        return min(
            10.0,
            self._backoff_seconds * (2**attempt) + self._random_value() * 0.2,
        )

    def _request(
        self,
        endpoint: str,
        *,
        params: Any = None,
        strip_holder_addresses: bool = False,
    ) -> tuple[Any, list[dict[str, Any]]]:
        endpoint = "/" + endpoint.lstrip("/")
        url = BASE_URL + endpoint
        logs: list[dict[str, Any]] = []
        for attempt in range(self._retries + 1):
            fetched_at = datetime.now(timezone.utc)
            response: httpx.Response | None = None
            payload: Any = None
            status: int | None = None
            try:
                response = self._client.get(url, params=params, headers=self._headers)
                status = response.status_code
                if status < 400:
                    try:
                        payload = response.json()
                    except ValueError:
                        payload = {"error": "non_json_response"}
                else:
                    payload = {"error": "provider_http_error"}
            except httpx.RequestError as exc:
                payload = {"error": type(exc).__name__}

            logs.append(
                {
                    "source": "coingecko",
                    "endpoint": endpoint,
                    "http_status": status,
                    "fetched_at": fetched_at,
                    "payload_json": sanitize_payload(
                        payload, strip_holder_addresses=strip_holder_addresses
                    ),
                }
            )
            retryable = status == 429 or (status is not None and 500 <= status <= 599)
            retryable = retryable or (response is None and attempt < self._retries)
            if retryable and attempt < self._retries:
                self._sleep(self._retry_delay(attempt, response))
                continue
            if status is None or status >= 400 or not isinstance(payload, dict):
                return None, logs
            return payload, logs
        return None, logs

    def fetch_tokens_multi(
        self, assets: list[dict[str, Any]]
    ) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
        """Batch token attributes plus included top pools in a single request."""
        valid = [
            asset
            for asset in assets
            if isinstance(asset.get("mint_address"), str) and asset["mint_address"]
        ]
        if not valid:
            return {}, []
        address_path = quote(
            ",".join(asset["mint_address"] for asset in valid), safe=","
        )
        payload, logs = self._request(
            f"/onchain/networks/solana/tokens/multi/{address_path}",
            params={"include": "top_pools"},
        )
        return parse_tokens_multi(payload), logs

    def fetch_pools_multi(
        self, pools: list[dict[str, Any]]
    ) -> tuple[dict[str, dict[str, Any] | None], list[dict[str, Any]]]:
        """Batch verified pool attributes, including 5m order flow and volume."""
        unique_pools = {
            pool["pool_address"]: pool
            for pool in pools
            if isinstance(pool.get("pool_address"), str) and pool["pool_address"]
        }
        pool_data: dict[str, dict[str, Any] | None] = {}
        raw_logs: list[dict[str, Any]] = []
        addresses = list(unique_pools)
        for chunk_start in range(0, len(addresses), POOLS_MULTI_BATCH):
            chunk = addresses[chunk_start : chunk_start + POOLS_MULTI_BATCH]
            address_path = quote(",".join(chunk), safe=",")
            payload, logs = self._request(
                f"/onchain/networks/solana/pools/multi/{address_path}",
                params={"include": "base_token,quote_token,dex"},
            )
            raw_logs.extend(logs)
            parsed_pools = parse_pools_multi(payload) if payload is not None else {}
            status = logs[-1]["http_status"] if logs else None
            for address in chunk:
                parsed = parsed_pools.get(address)
                if parsed is not None:
                    parsed["http_status"] = status
                pool_data[address] = parsed
        return pool_data, raw_logs

    def fetch_pool_ohlcv_minute(
        self, pool_address: str, *, token_side: str, limit: int = 60
    ) -> tuple[Any, list[dict[str, Any]]]:
        if token_side not in {"base", "quote"}:
            raise ValueError("token_side must be 'base' or 'quote'.")
        if not 1 <= limit <= 1000:
            raise ValueError("OHLCV limit must be between 1 and 1000.")
        pool_path = quote(pool_address, safe="")
        return self._request(
            f"/onchain/networks/solana/pools/{pool_path}/ohlcv/minute",
            params={
                "aggregate": 1,
                "limit": limit,
                "currency": "usd",
                "token": token_side,
            },
        )

    def fetch_top_holders(
        self, mint_address: str, *, holders: int = 20
    ) -> tuple[Any, list[dict[str, Any]]]:
        mint_path = quote(mint_address, safe="")
        return self._request(
            f"/onchain/networks/solana/tokens/{mint_path}/top_holders",
            params={"holders": holders},
            strip_holder_addresses=True,
        )

    def fetch_token_info(
        self, mint_address: str
    ) -> tuple[Any, list[dict[str, Any]]]:
        mint_path = quote(mint_address, safe="")
        return self._request(f"/onchain/networks/solana/tokens/{mint_path}/info")

    def fetch_pool_ohlcv(
        self,
        pool_address: str,
        *,
        token_side: str,
        limit: int = 1000,
    ) -> tuple[Any, list[dict[str, Any]]]:
        if token_side not in {"base", "quote"}:
            raise ValueError("token_side must be 'base' or 'quote'.")
        if not 1 <= limit <= 1000:
            raise ValueError("OHLCV limit must be between 1 and 1000.")
        pool_path = quote(pool_address, safe="")
        return self._request(
            f"/onchain/networks/solana/pools/{pool_path}/ohlcv/hour",
            params={
                "aggregate": 1,
                "limit": limit,
                "currency": "usd",
                "token": token_side,
            },
        )


def price_for_asset_in_pool(
    asset: dict[str, Any],
    pool: dict[str, Any] | None,
) -> Decimal | None:
    if not pool:
        return None
    asset_mint = asset.get("mint_address")
    if asset_mint and pool.get("base_mint_address") == asset_mint:
        return pool.get("base_price_usd")
    if asset_mint and pool.get("quote_mint_address") == asset_mint:
        return pool.get("quote_price_usd")
    return None
