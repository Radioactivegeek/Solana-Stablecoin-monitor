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


def parse_pool_detail(payload: Any, expected_pool_address: str) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    data = payload.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("attributes"), dict):
        return None
    attributes = data["attributes"]
    address = attributes.get("address")
    if address != expected_pool_address:
        return None
    included = _included_attributes(payload)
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
    dex_relation = relationships.get("dex", {})
    dex_data = dex_relation.get("data", {}) if isinstance(dex_relation, dict) else {}
    dex_attrs = included.get(dex_data.get("id"), {}) if isinstance(dex_data, dict) else {}
    base = token_info("base")
    quote_token = token_info("quote")
    return {
        "pool_address": address,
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
        "source": "coingecko_onchain",
        "attribution": ATTRIBUTION,
    }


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

    def fetch_all(
        self,
        assets: list[dict[str, Any]],
        pools: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        asset_data: dict[str, dict[str, Any]] = {
            asset["symbol"]: {
                "token_price_usd": None,
                "mint_authority_active": None,
                "freeze_authority_active": None,
                "top10_holder_share_pct": None,
                "top_holders_json": None,
                "source_status": {},
            }
            for asset in assets
        }
        pool_data: dict[str, dict[str, Any] | None] = {}
        raw_logs: list[dict[str, Any]] = []
        valid_assets = [
            asset
            for asset in assets
            if isinstance(asset.get("mint_address"), str) and asset["mint_address"]
        ]

        if valid_assets:
            addresses = [asset["mint_address"] for asset in valid_assets]
            address_path = quote(",".join(addresses), safe=",")
            payload, logs = self._request(
                f"/onchain/simple/networks/solana/token_price/{address_path}"
            )
            raw_logs.extend(logs)
            prices = parse_token_prices(payload) if payload is not None else {}
            for asset in valid_assets:
                mint = asset["mint_address"]
                symbol = asset["symbol"]
                asset_data[symbol]["token_price_usd"] = prices.get(mint)
                asset_data[symbol]["source_status"]["token_price"] = (
                    logs[-1]["http_status"] if logs else None
                )

        for asset in valid_assets:
            symbol = asset["symbol"]
            mint_path = quote(asset["mint_address"], safe="")
            info_payload, info_logs = self._request(
                f"/onchain/networks/solana/tokens/{mint_path}/info"
            )
            raw_logs.extend(info_logs)
            if info_payload is not None:
                asset_data[symbol].update(parse_authority_flags(info_payload))
            asset_data[symbol]["source_status"]["token_info"] = (
                info_logs[-1]["http_status"] if info_logs else None
            )

            holders_payload, holder_logs = self._request(
                f"/onchain/networks/solana/tokens/{mint_path}/top_holders",
                strip_holder_addresses=True,
            )
            raw_logs.extend(holder_logs)
            if holders_payload is not None:
                share, sanitized_holders = parse_top10_share(holders_payload)
                asset_data[symbol]["top10_holder_share_pct"] = share
                asset_data[symbol]["top_holders_json"] = sanitized_holders
            asset_data[symbol]["source_status"]["top_holders"] = (
                holder_logs[-1]["http_status"] if holder_logs else None
            )

        unique_pools = {
            pool["pool_address"]: pool
            for pool in pools
            if isinstance(pool.get("pool_address"), str) and pool["pool_address"]
        }
        for address in unique_pools:
            pool_path = quote(address, safe="")
            payload, logs = self._request(
                f"/onchain/networks/solana/pools/{pool_path}",
                params={"include": "base_token,quote_token,dex"},
            )
            raw_logs.extend(logs)
            parsed = parse_pool_detail(payload, address) if payload is not None else None
            if parsed is not None:
                parsed["http_status"] = logs[-1]["http_status"] if logs else None
            pool_data[address] = parsed

        return {"assets": asset_data, "pools": pool_data}, raw_logs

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
