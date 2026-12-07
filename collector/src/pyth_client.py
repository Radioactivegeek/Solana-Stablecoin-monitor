"""Pyth Hermes REST client; unavailable feeds remain explicit null observations."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable

import httpx

from coingecko_client import parse_decimal, sanitize_payload

HERMES_URL = "https://hermes.pyth.network/v2/updates/price/latest"
logger = logging.getLogger(__name__)


def parse_latest_prices(
    payload: Any,
    *,
    now_epoch: int | float | None = None,
) -> dict[str, dict[str, Decimal | int | None]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("parsed"), list):
        return {}
    now_value = now_epoch if now_epoch is not None else datetime.now(timezone.utc).timestamp()
    parsed: dict[str, dict[str, Decimal | int | None]] = {}
    for item in payload["parsed"]:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        price_data = item.get("price")
        if not isinstance(price_data, dict):
            continue
        price = parse_decimal(price_data.get("price"))
        confidence = parse_decimal(price_data.get("conf"))
        exponent = price_data.get("expo")
        publish_time = price_data.get("publish_time")
        if (
            price is None
            or confidence is None
            or isinstance(exponent, bool)
            or not isinstance(exponent, int)
            or isinstance(publish_time, bool)
            or not isinstance(publish_time, (int, float))
        ):
            continue
        scale = Decimal(10) ** exponent
        published_price = price * scale
        published_confidence = confidence * scale
        parsed[item["id"].lower()] = {
            "oracle_price_usd": published_price,
            "oracle_confidence_usd": published_confidence,
            "oracle_age_sec": max(0, int(now_value - publish_time)),
            "publish_time": int(publish_time),
        }
    return parsed


class PythClient:
    def __init__(
        self,
        api_key: str | None = None,
        *,
        client: httpx.Client | None = None,
        timeout: float = 12.0,
        now_epoch: Callable[[], float] | None = None,
    ) -> None:
        self._api_key = (api_key if api_key is not None else os.getenv("PYTH_API_KEY", "")).strip()
        self._client = client or httpx.Client(
            timeout=httpx.Timeout(timeout, connect=min(timeout, 8.0))
        )
        self._owns_client = client is None
        self._now_epoch = now_epoch or (lambda: datetime.now(timezone.utc).timestamp())

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "PythClient":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def fetch_all(
        self, assets: list[dict[str, Any]]
    ) -> tuple[dict[str, dict[str, Decimal | int | None]], list[dict[str, Any]]]:
        observations = {
            asset["symbol"]: {
                "oracle_price_usd": None,
                "oracle_confidence_usd": None,
                "oracle_age_sec": None,
                "publish_time": None,
            }
            for asset in assets
        }
        feeds: dict[str, str] = {
            asset["pyth_feed_id"].lower(): asset["symbol"]
            for asset in assets
            if isinstance(asset.get("pyth_feed_id"), str) and asset["pyth_feed_id"]
        }
        if not feeds:
            return observations, []

        fetched_at = datetime.now(timezone.utc)
        endpoint = "/v2/updates/price/latest"
        log_entry: dict[str, Any] = {
            "source": "pyth",
            "endpoint": endpoint,
            "http_status": None,
            "fetched_at": fetched_at,
            "payload_json": None,
        }
        if not self._api_key:
            logger.warning("Pyth Hermes API key is not configured; oracle values are unavailable.")
            log_entry["payload_json"] = {"error": "PYTH_API_KEY_not_configured"}
            return observations, [log_entry]

        try:
            response = self._client.get(
                HERMES_URL,
                params=[("ids[]", feed_id) for feed_id in feeds],
                headers={"Authorization": f"Bearer {self._api_key}"},
            )
            log_entry["http_status"] = response.status_code
            if response.status_code >= 400:
                logger.warning(
                    "Pyth Hermes returned HTTP %s; oracle values are unavailable.",
                    response.status_code,
                )
                log_entry["payload_json"] = {"error": "provider_http_error"}
                return observations, [log_entry]
            try:
                payload = response.json()
            except ValueError:
                logger.warning("Pyth Hermes returned a non-JSON response.")
                log_entry["payload_json"] = {"error": "non_json_response"}
                return observations, [log_entry]
            log_entry["payload_json"] = sanitize_payload(payload)
        except httpx.RequestError as exc:
            logger.warning("Pyth Hermes request failed (%s); oracle values are unavailable.", type(exc).__name__)
            log_entry["payload_json"] = {"error": type(exc).__name__}
            return observations, [log_entry]

        by_feed = parse_latest_prices(payload, now_epoch=self._now_epoch())
        for feed_id, symbol in feeds.items():
            observation = by_feed.get(feed_id)
            if observation is not None:
                observations[symbol] = observation
        return observations, [log_entry]
