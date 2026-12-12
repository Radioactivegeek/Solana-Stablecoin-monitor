"""Scheduled CoinGecko-only collector for institutional stablecoin risk telemetry.

Market, pool, exit-depth, order-flow and holder data come exclusively from the
CoinGecko Onchain API. The collector no longer calls Pyth or decodes raw AMM vault
layouts; Solana RPC is reserved for read-only mint verification and Collateral
Stress scans in the web app.

Every active asset falls back to token-level ``price_usd`` and
``total_reserve_in_usd`` when its verified stable pool list is temporarily sparse,
so a successful run never persists a null price or null liquidity for a verified
mint.
"""

from __future__ import annotations

import json
import logging
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from alerts import process_asset_alert
from coingecko_client import (
    ATTRIBUTION,
    CoinGeckoClient,
    parse_authority_flags,
    parse_pool_ohlcv_minute,
    parse_top_holders,
    price_for_asset_in_pool,
)
from db import (
    ROOT,
    complete_collector_run,
    get_latest_asset_snapshot_state,
    get_previous_asset_snapshot,
    get_previous_holder_snapshot,
    insert_asset_snapshot,
    insert_collector_run,
    insert_holder_snapshot,
    insert_pool_snapshot,
    insert_raw_api_logs,
    open_connection,
    scrub_raw_api_log_endpoints,
)
from scoring import METHODOLOGY_VERSION, score_snapshot

logger = logging.getLogger("collector")
REGISTRY_PATH = ROOT / "collector" / "config" / "registry.json"
MINUTE_CANDLE_LIMIT = 60
TOP_HOLDERS_LIMIT = 20


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return result if result.is_finite() else None


def _float(value: Any) -> float | None:
    parsed = _decimal(value)
    return float(parsed) if parsed is not None else None


def _market_float(value: Any) -> float | None:
    number = _float(value)
    return number if number is not None and math.isfinite(number) else None


def liquidity_weighted_dex_price(
    pool_observations: list[dict[str, Any]],
) -> Decimal | None:
    """Legacy reserve-weighted mean, retained for reporting back-compat."""
    weighted_sum = Decimal(0)
    total_weight = Decimal(0)
    for pool in pool_observations:
        price = _decimal(pool.get("price_usd"))
        liquidity = _decimal(pool.get("liquidity_usd"))
        if price is None or liquidity is None or liquidity <= 0 or price <= 0:
            continue
        weighted_sum += price * liquidity
        total_weight += liquidity
    if total_weight <= 0:
        return None
    return weighted_sum / total_weight


def reserve_weighted_median_price(
    pool_observations: list[dict[str, Any]],
) -> Decimal | None:
    points = [
        (price, weight)
        for price, weight in (
            (_decimal(pool.get("price_usd")), _decimal(pool.get("liquidity_usd")))
            for pool in pool_observations
        )
        if price is not None and price > 0 and weight is not None and weight > 0
    ]
    if not points:
        return None
    points.sort(key=lambda pair: pair[0])
    total = sum(weight for _, weight in points)
    cumulative = Decimal(0)
    for price, weight in points:
        cumulative += weight
        if cumulative >= total / 2:
            return price
    return points[-1][0]


def exit_depth_usd(liquidity_usd: Any, impact: float) -> float | None:
    """Constant-product exit capacity: (L/2) * (sqrt(1+impact) - 1)."""
    liquidity = _float(liquidity_usd)
    if liquidity is None or liquidity <= 0 or impact <= 0:
        return None
    return round((liquidity / 2.0) * (math.sqrt(1.0 + impact) - 1.0), 2)


def realized_volatility_pct(price_history: list[dict[str, Any]]) -> float | None:
    """Root-mean-square of observed snapshot returns as a percentage of price."""
    points: list[tuple[datetime, float]] = []
    for item in price_history:
        if not isinstance(item, dict):
            continue
        captured_at = item.get("captured_at")
        price = _float(item.get("dex_price_usd"))
        if isinstance(captured_at, datetime) and price is not None and price > 0:
            points.append((captured_at, price))
    points.sort(key=lambda pair: pair[0])
    returns: list[float] = []
    for (_, previous), (_, current) in zip(points, points[1:]):
        if previous > 0:
            returns.append(abs((current - previous) / previous) * 100)
    if not returns:
        return None
    return round(math.sqrt(sum(value * value for value in returns) / len(returns)), 6)


def _load_registry() -> dict[str, Any]:
    with REGISTRY_PATH.open("r", encoding="utf-8") as file:
        registry = json.load(file)
    assets = registry.get("assets")
    if not isinstance(assets, list) or not assets:
        raise RuntimeError("The verified registry contains no assets.")
    if any(not isinstance(asset, dict) for asset in assets):
        raise RuntimeError("The verified registry contains an invalid asset entry.")
    return registry


def _fetch_registry_ids(
    connection: Any,
) -> tuple[dict[str, int], dict[tuple[str, str], int]]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT id, symbol FROM stablecoins WHERE is_active = TRUE")
        asset_ids = {row[1]: row[0] for row in cursor.fetchall()}
        cursor.execute("SELECT id, stablecoin_id, pool_address FROM pools")
        pool_rows = cursor.fetchall()
    pool_ids = {
        (symbol, address): pool_id
        for pool_id, stablecoin_id, address in pool_rows
        for symbol, asset_id in asset_ids.items()
        if stablecoin_id == asset_id
    }
    return asset_ids, pool_ids


def _stable_pool_observation(
    asset: dict[str, Any],
    registry_pool: dict[str, Any],
    provider_pool: dict[str, Any] | None,
    verified_stable_mints: set[str],
) -> dict[str, Any] | None:
    if not provider_pool:
        return None
    pair_mints = {
        provider_pool.get("base_mint_address"),
        provider_pool.get("quote_mint_address"),
    }
    if (
        None in pair_mints
        or len(pair_mints) != 2
        or not pair_mints.issubset(verified_stable_mints)
        or asset.get("mint_address") not in pair_mints
    ):
        return None
    price = price_for_asset_in_pool(asset, provider_pool)
    price_value = _float(price)
    liquidity = _float(provider_pool.get("liquidity_usd"))
    if price_value is None or price_value <= 0 or liquidity is None or liquidity <= 0:
        return None
    return {
        "pool_address": registry_pool["pool_address"],
        "dex_name": provider_pool.get("dex_name"),
        "base_symbol": provider_pool.get("base_symbol"),
        "quote_symbol": provider_pool.get("quote_symbol"),
        "price_usd": price,
        "liquidity_usd": provider_pool.get("liquidity_usd"),
        "volume_24h_usd": provider_pool.get("volume_24h_usd"),
        "volume_m5_usd": provider_pool.get("volume_m5_usd"),
        "price_change_m5_pct": provider_pool.get("price_change_m5_pct"),
        "buys_m5": provider_pool.get("buys_m5") or 0,
        "sells_m5": provider_pool.get("sells_m5") or 0,
        "buyers_m5": provider_pool.get("buyers_m5") or 0,
        "sellers_m5": provider_pool.get("sellers_m5") or 0,
    }


def _sum_optional(values: list[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    return round(sum(present), 6) if present else None


def _price_dispersion_bps(prices: list[float]) -> float | None:
    if len(prices) < 2:
        return None
    mean = sum(prices) / len(prices)
    if mean <= 0:
        return None
    variance = sum((price - mean) ** 2 for price in prices) / len(prices)
    return math.sqrt(variance) / mean * 10_000


def _within_15bps_share(prices: list[float]) -> float | None:
    if not prices:
        return None
    within = sum(1 for price in prices if abs(price - 1.0) <= 0.0015)
    return within / len(prices)


def _volume_weighted_change(observations: list[dict[str, Any]]) -> float | None:
    weighted = [
        (change, max(volume or 0.0, 1.0))
        for change, volume in (
            (_float(row.get("price_change_m5_pct")), _float(row.get("volume_m5_usd")))
            for row in observations
        )
        if change is not None
    ]
    if not weighted:
        return None
    total_weight = sum(weight for _, weight in weighted)
    return round(sum(change * weight for change, weight in weighted) / total_weight, 6)


def _previous_pool_count(previous_24h: dict[str, Any] | None) -> int | None:
    if not previous_24h:
        return None
    signals = previous_24h.get("signal_scores_json")
    if not isinstance(signals, dict):
        return None
    raw = (signals.get("signals") or {}).get("exit_depth", {}).get("raw", {})
    count = raw.get("active_pool_count") if isinstance(raw, dict) else None
    return int(count) if isinstance(count, (int, float)) else None


def _compute_metrics(
    asset: dict[str, Any],
    pools: list[dict[str, Any]],
    provider_pool_data: dict[str, dict[str, Any] | None],
    verified_stable_mints: set[str],
    minute_candles: list[dict[str, Any]],
    token_data: dict[str, Any],
    holders: dict[str, Any] | None,
    previous_24h: dict[str, Any] | None,
    previous_holder: dict[str, Any] | None,
    captured_at: datetime,
    *,
    own_pool_addresses: set[str] | None = None,
) -> tuple[dict[str, Any], list[tuple[dict[str, Any], dict[str, Any]]]]:
    observations: list[dict[str, Any]] = []
    pool_records: list[tuple[dict[str, Any], dict[str, Any]]] = []
    own_addresses = own_pool_addresses or {
        pool["pool_address"] for pool in pools
    }
    for registry_pool in pools:
        address = registry_pool["pool_address"]
        observation = _stable_pool_observation(
            asset,
            registry_pool,
            provider_pool_data.get(address),
            verified_stable_mints,
        )
        if observation is None:
            continue
        observations.append(observation)
        if address not in own_addresses:
            continue
        pool_records.append(
            (
                registry_pool,
                {
                    "base_reserve": None,
                    "quote_reserve": None,
                    "dominance_pct": None,
                    "liquidity_usd": observation["liquidity_usd"],
                    "volume_24h_usd": observation["volume_24h_usd"],
                    "price_usd": observation["price_usd"],
                    "source": "coingecko_onchain",
                },
            )
        )

    token_price = token_data.get("price_usd")
    token_reserve = token_data.get("total_reserve_in_usd")
    token_volume = token_data.get("volume_24h_usd")

    dex_price = reserve_weighted_median_price(observations)
    if dex_price is None:
        dex_price = _decimal(token_price)

    pool_liquidity = _sum_optional(
        [_float(row.get("liquidity_usd")) for row in observations]
    )
    total_liquidity = pool_liquidity if pool_liquidity and pool_liquidity > 0 else _float(token_reserve)
    volume_24h = _sum_optional(
        [_float(row.get("volume_24h_usd")) for row in observations]
    )
    if volume_24h is None:
        volume_24h = _float(token_volume)
    volume_m5 = _sum_optional(
        [_float(row.get("volume_m5_usd")) for row in observations]
    )
    buys_m5 = sum(int(row.get("buys_m5") or 0) for row in observations)
    sells_m5 = sum(int(row.get("sells_m5") or 0) for row in observations)
    buyers_m5 = sum(int(row.get("buyers_m5") or 0) for row in observations)
    sellers_m5 = sum(int(row.get("sellers_m5") or 0) for row in observations)

    pool_prices = [
        _float(row.get("price_usd"))
        for row in observations
        if _float(row.get("price_usd")) is not None
    ]
    dispersion_bps = _price_dispersion_bps(pool_prices)
    within_15bps = _within_15bps_share(pool_prices)
    active_pool_count = len(observations)

    prior_liquidity = (
        _float(previous_24h.get("total_liquidity_usd")) if previous_24h else None
    )
    reserve_decay = 0.0
    if (
        total_liquidity is not None
        and prior_liquidity is not None
        and prior_liquidity > 0
    ):
        reserve_decay = round(
            (total_liquidity - prior_liquidity) / prior_liquidity * 100, 6
        )
    prior_pool_count = _previous_pool_count(previous_24h)
    pool_count_delta = (
        active_pool_count - prior_pool_count if prior_pool_count is not None else 0
    )

    holder_payload = holders or {}
    non_exchange_top10 = _float(holder_payload.get("non_exchange_top10_pct"))
    exchange_share = _float(holder_payload.get("exchange_share_pct"))
    prior_holder_share = (
        _float(previous_holder.get("top10_holder_share_pct"))
        if previous_holder
        else None
    )
    holder_churn = (
        round(non_exchange_top10 - prior_holder_share, 6)
        if non_exchange_top10 is not None and prior_holder_share is not None
        else 0.0
    )

    score_inputs = {
        "minute_candles": minute_candles,
        "pool_prices": [
            {"price_usd": row.get("price_usd"), "liquidity_usd": row.get("liquidity_usd")}
            for row in observations
        ],
        "total_stable_liquidity_usd": total_liquidity,
        "active_pool_count": active_pool_count,
        "pool_count_delta_24h": pool_count_delta,
        "reserve_decay_24h_pct": reserve_decay,
        "volume_24h_usd": volume_24h,
        "volume_m5_usd": volume_m5,
        "buys_m5": buys_m5,
        "sells_m5": sells_m5,
        "buyers_m5": buyers_m5,
        "sellers_m5": sellers_m5,
        "price_change_m5_pct": _volume_weighted_change(observations),
        "non_exchange_top10_pct": non_exchange_top10,
        "exchange_share_pct": exchange_share,
        "holder_churn_24h_pct": holder_churn,
        "dispersion_bps": dispersion_bps,
        "pool_prices_within_15bps_pct": within_15bps,
    }

    snapshot = {
        "captured_at": captured_at,
        "dex_price_usd": dex_price,
        "oracle_price_usd": None,
        "oracle_confidence_usd": None,
        "oracle_age_sec": None,
        "dex_oracle_spread_pct": None,
        "total_liquidity_usd": total_liquidity,
        "liquidity_24h_change_pct": reserve_decay,
        "worst_pool_dominance_pct": None,
        "worst_pool_zscore": None,
        "top10_holder_share_pct": non_exchange_top10,
        "top10_holder_delta_pts": holder_churn,
        "signal_scores_json": {},
        "peg_health_score": None,
        "status": "Unknown",
        "_score_inputs": score_inputs,
    }
    return snapshot, pool_records


def _select_ohlcv_pool(
    pools: list[dict[str, Any]],
    provider_pool_data: dict[str, dict[str, Any] | None],
    verified_stable_mints: set[str],
    asset: dict[str, Any],
) -> tuple[str, str] | None:
    """Pick the deepest verified stable pool and the asset's side within it."""
    candidates: list[tuple[float, str, str, float]] = []
    for registry_pool in pools:
        address = registry_pool["pool_address"]
        observation = _stable_pool_observation(
            asset,
            registry_pool,
            provider_pool_data.get(address),
            verified_stable_mints,
        )
        if observation is None:
            continue
        provider_pool = provider_pool_data.get(address) or {}
        side = (
            "base"
            if provider_pool.get("base_mint_address") == asset.get("mint_address")
            else "quote"
        )
        liquidity = _float(observation.get("liquidity_usd")) or 0.0
        price = _float(observation.get("price_usd")) or 0.0
        candidates.append((liquidity, address, side, price))
    if not candidates:
        return None
    median = reserve_weighted_median_price(
        [{"price_usd": price, "liquidity_usd": liquidity} for liquidity, _, _, price in candidates]
    )
    median_price = _float(median)
    representative = [
        candidate
        for candidate in candidates
        if median_price is not None
        and abs(candidate[3] - median_price) <= 0.0015
    ] or candidates
    _, address, side, _ = max(representative, key=lambda item: item[0])
    return address, side


def run_collection() -> dict[str, Any]:
    load_dotenv(ROOT / ".env", override=False)
    api_key = os.getenv("COINGECKO_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "COINGECKO_API_KEY is required; the collector is CoinGecko-only."
        )
    registry = _load_registry()
    assets = [
        asset
        for asset in registry["assets"]
        if asset.get("is_active") and asset.get("mint_verified") is True
    ]
    verified_stable_mints = {
        asset["mint_address"]
        for asset in assets
        if isinstance(asset.get("mint_address"), str)
    }
    pools = [
        pool
        for asset in assets
        for pool in asset.get("pools", [])
        if isinstance(pool.get("pool_address"), str)
    ]
    unique_pools = {pool["pool_address"]: pool for pool in pools}
    started_at = datetime.now(timezone.utc)
    connection = open_connection()
    run_id: int | None = None
    try:
        scrubbed_endpoints = scrub_raw_api_log_endpoints(connection)
        if scrubbed_endpoints:
            logger.warning(
                "Removed query strings or URL credentials from %s existing raw log endpoints.",
                scrubbed_endpoints,
            )
        connection.commit()
        run_id = insert_collector_run(connection, started_at)
        asset_ids, pool_ids = _fetch_registry_ids(connection)
        connection.commit()
        missing_assets = sorted(set(asset["symbol"] for asset in assets) - set(asset_ids))
        if missing_assets:
            raise RuntimeError(
                "Active stablecoins missing from Supabase: " + ", ".join(missing_assets)
            )

        raw_logs: list[dict[str, Any]] = []
        with CoinGeckoClient(api_key) as coingecko:
            token_data, logs = coingecko.fetch_tokens_multi(assets)
            raw_logs.extend(logs)
            provider_pool_data, pool_logs = coingecko.fetch_pools_multi(
                list(unique_pools.values())
            )
            raw_logs.extend(pool_logs)

            candles_by_symbol: dict[str, list[dict[str, Any]]] = {}
            holders_by_symbol: dict[str, dict[str, Any] | None] = {}
            info_by_symbol: dict[str, dict[str, Any]] = {}
            for asset in assets:
                symbol = asset["symbol"]
                mint = asset.get("mint_address")
                if not isinstance(mint, str) or not mint:
                    continue
                pool_selection = _select_ohlcv_pool(
                    list(unique_pools.values()),
                    provider_pool_data,
                    verified_stable_mints,
                    asset,
                )
                if pool_selection:
                    pool_address, token_side = pool_selection
                    ohlcv_payload, ohlcv_logs = coingecko.fetch_pool_ohlcv_minute(
                        pool_address,
                        token_side=token_side,
                        limit=MINUTE_CANDLE_LIMIT,
                    )
                    raw_logs.extend(ohlcv_logs)
                    candles_by_symbol[symbol] = parse_pool_ohlcv_minute(ohlcv_payload)
                else:
                    candles_by_symbol[symbol] = []

                holders_payload, holder_logs = coingecko.fetch_top_holders(
                    mint, holders=TOP_HOLDERS_LIMIT
                )
                raw_logs.extend(holder_logs)
                holders_by_symbol[symbol] = (
                    parse_top_holders(holders_payload)
                    if holders_payload is not None
                    else None
                )

                info_payload, info_logs = coingecko.fetch_token_info(mint)
                raw_logs.extend(info_logs)
                info_by_symbol[symbol] = (
                    parse_authority_flags(info_payload) if info_payload else {}
                )

        if not token_data:
            raise RuntimeError(
                "CoinGecko token batch returned no verified token attributes."
            )

        captured_at = datetime.now(timezone.utc)
        snapshots: list[tuple[dict[str, Any], int, dict[str, Any], list[Any]]] = []
        warnings: list[str] = []
        for asset in assets:
            symbol = asset["symbol"]
            previous_24h = get_previous_asset_snapshot(
                connection,
                asset_ids[symbol],
                before=captured_at - timedelta(hours=23),
                after=captured_at - timedelta(hours=25),
            )
            if (
                previous_24h is not None
                and previous_24h.get("methodology_version") != METHODOLOGY_VERSION
            ):
                # A prior-methodology snapshot tracked a different pool set; a
                # comparison would fabricate a reserve "change".
                previous_24h = None
            previous_holder = get_previous_holder_snapshot(
                connection,
                asset_ids[symbol],
                before=captured_at,
                after=captured_at - timedelta(hours=25),
            )
            snapshot, pool_records = _compute_metrics(
                asset,
                list(unique_pools.values()),
                provider_pool_data,
                verified_stable_mints,
                candles_by_symbol.get(symbol, []),
                token_data.get(symbol, {}),
                holders_by_symbol.get(symbol),
                previous_24h,
                previous_holder,
                captured_at,
                own_pool_addresses={
                    pool["pool_address"] for pool in asset.get("pools", [])
                },
            )
            previous_state = get_latest_asset_snapshot_state(
                connection, asset_ids[symbol], before=captured_at
            )
            score_inputs = {
                **snapshot,
                **snapshot.get("_score_inputs", {}),
            }
            score = score_snapshot(
                score_inputs,
                now=captured_at,
                previous=previous_state,
                asset_meta={
                    "symbol": symbol,
                    "mint_authority_active": asset.get("mint_authority_active"),
                    "freeze_authority_active": asset.get("freeze_authority_active"),
                    "authority_metadata_source": "verified registry configuration",
                },
            )
            snapshot.pop("_score_inputs", None)
            snapshot.update(
                {
                    "peg_health_score": score["peg_health_score"],
                    "status": score["status"],
                    "worst_pool_zscore": score["worst_pool_zscore"],
                    "signal_scores_json": score["signal_scores_json"],
                }
            )
            snapshots.append((asset, asset_ids[symbol], snapshot, pool_records))
            if snapshot["dex_price_usd"] is None:
                warnings.append(f"{symbol}: CoinGecko returned no usable price")
            if snapshot["total_liquidity_usd"] is None:
                warnings.append(f"{symbol}: CoinGecko returned no usable liquidity")
            if snapshot["top10_holder_share_pct"] is None:
                warnings.append(f"{symbol}: CoinGecko top-holder observation unavailable")
            if not candles_by_symbol.get(symbol):
                warnings.append(f"{symbol}: minute OHLCV unavailable")

        connection.commit()
        with connection.transaction():
            insert_raw_api_logs(connection, run_id=run_id, records=raw_logs)
            for asset, stablecoin_id, snapshot, pool_records in snapshots:
                for registry_pool, pool_data in pool_records:
                    pool_id = pool_ids.get(
                        (asset["symbol"], registry_pool["pool_address"])
                    )
                    if pool_id is None:
                        logger.warning(
                            "%s: pool %s association missing from Supabase",
                            asset["symbol"],
                            registry_pool["pool_address"],
                        )
                        continue
                    insert_pool_snapshot(
                        connection,
                        run_id=run_id,
                        pool_id=pool_id,
                        captured_at=captured_at,
                        pool_data=pool_data,
                    )
                insert_holder_snapshot(
                    connection,
                    run_id=run_id,
                    stablecoin_id=stablecoin_id,
                    captured_at=captured_at,
                    top10_share_pct=snapshot["top10_holder_share_pct"],
                    top_holders_json=holders_by_symbol.get(asset["symbol"]),
                )
                insert_asset_snapshot(
                    connection,
                    run_id=run_id,
                    stablecoin_id=stablecoin_id,
                    snapshot=snapshot,
                )

        alerts_fired: dict[str, int] = {}
        for asset, stablecoin_id, snapshot, _ in snapshots:
            fired = process_asset_alert(
                connection,
                stablecoin_id=stablecoin_id,
                symbol=asset["symbol"],
                snapshot=snapshot,
                now=captured_at,
            )
            alerts_fired[asset["symbol"]] = int(fired)

        completed_at = datetime.now(timezone.utc)
        complete_collector_run(
            connection,
            run_id,
            completed_at=completed_at,
            status="succeeded",
            assets_processed=len(snapshots),
            error_summary=None,
        )
        logger.info(
            "Collection run %s succeeded; %s assets scored.",
            run_id,
            len(snapshots),
        )
        return {
            "run_id": run_id,
            "status": "succeeded",
            "started_at": started_at.isoformat(),
            "completed_at": completed_at.isoformat(),
            "assets_processed": len(snapshots),
            "snapshots": {
                asset["symbol"]: snapshot for asset, _, snapshot, _ in snapshots
            },
            "alerts_fired": alerts_fired,
            "warnings": list(dict.fromkeys(warnings)),
            "attribution": ATTRIBUTION,
        }
    except Exception as exc:
        if run_id is not None:
            try:
                complete_collector_run(
                    connection,
                    run_id,
                    completed_at=datetime.now(timezone.utc),
                    status="failed",
                    assets_processed=0,
                    error_summary=f"Collector failure: {type(exc).__name__}",
                )
            except Exception:
                logger.exception("Could not mark collector run as failed.")
        raise
    finally:
        connection.close()


def main() -> int:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    try:
        result = run_collection()
    except Exception:
        logger.exception("Collector execution failed.")
        return 1
    for symbol, snapshot in result["snapshots"].items():
        signals = snapshot.get("signal_scores_json", {}).get("signals", {})
        available = sum(bool(signal.get("available")) for signal in signals.values())
        parameters = snapshot.get("signal_scores_json", {}).get(
            "protocol_parameters", {}
        )
        peg_raw = signals.get("peg_stability", {}).get("raw", {})
        exit_raw = signals.get("exit_depth", {}).get("raw", {})
        logger.info(
            "%s: dex_price=%s liquidity=%s slip_10m=%s; %s/6 pillars; "
            "score=%s status=%s max_ltv=%s supply_cap=%s",
            symbol,
            snapshot["dex_price_usd"],
            snapshot["total_liquidity_usd"],
            exit_raw.get("slippage_10m_pct"),
            available,
            snapshot["peg_health_score"],
            snapshot["status"],
            parameters.get("suggested_max_ltv_pct"),
            parameters.get("recommended_supply_cap_usd"),
        )
        logger.debug("%s peg raw: %s", symbol, peg_raw)
    if result.get("warnings"):
        logger.warning("Warnings: %s", "; ".join(result["warnings"]))
    logger.info("Final collector status: %s", result["status"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
