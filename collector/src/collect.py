"""Scheduled collector entry point for CoinGecko, Pyth, and Helius observations."""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from coingecko_client import CoinGeckoClient, price_for_asset_in_pool
from db import (
    ROOT,
    complete_collector_run,
    get_previous_asset_snapshot,
    insert_asset_snapshot,
    insert_collector_run,
    insert_holder_snapshot,
    insert_pool_snapshot,
    insert_raw_api_logs,
    open_connection,
)
from pyth_client import PythClient
from solana_rpc import (
    compute_dominance_pct,
    discover_pool_vaults,
    fetch_vault_balances,
    save_pool_vaults,
)

logger = logging.getLogger("collector")
REGISTRY_PATH = ROOT / "collector" / "config" / "registry.json"
VAULTS_PATH = ROOT / "collector" / "config" / "pool_vaults.json"


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return result if result.is_finite() else None


def liquidity_weighted_dex_price(
    pool_observations: list[dict[str, Any]],
) -> Decimal | None:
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


def _load_registry() -> dict[str, Any]:
    with REGISTRY_PATH.open("r", encoding="utf-8") as file:
        registry = json.load(file)
    assets = registry.get("assets")
    if not isinstance(assets, list) or not assets:
        raise RuntimeError("The verified registry contains no assets.")
    if any(not isinstance(asset, dict) for asset in assets):
        raise RuntimeError("The verified registry contains an invalid asset entry.")
    return registry


def _fetch_registry_ids(connection: Any) -> tuple[dict[str, int], dict[tuple[str, str], int]]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT id, symbol FROM stablecoins WHERE is_active = TRUE")
        asset_ids = {row[1]: row[0] for row in cursor.fetchall()}
        cursor.execute(
            "SELECT id, stablecoin_id, pool_address FROM pools"
        )
        pool_rows = cursor.fetchall()
    pool_ids = {
        (symbol, address): pool_id
        for pool_id, stablecoin_id, address in pool_rows
        for symbol, asset_id in asset_ids.items()
        if stablecoin_id == asset_id
    }
    return asset_ids, pool_ids


def _reserve_for(
    mapping: dict[str, Any] | None,
    balances: dict[str, dict[str, Any] | None],
    vault_key: str,
    mint_key: str,
    decimals_key: str,
) -> Decimal | None:
    if not mapping:
        return None
    vault = mapping.get(vault_key)
    mint = mapping.get(mint_key)
    decimals = mapping.get(decimals_key)
    balance = balances.get(vault) if vault else None
    if not isinstance(balance, dict):
        return None
    if balance.get("mint") != mint or balance.get("decimals") != decimals:
        return None
    return _decimal(balance.get("amount"))


def _compute_metrics(
    asset: dict[str, Any],
    pools: list[dict[str, Any]],
    provider_pool_data: dict[str, dict[str, Any] | None],
    vault_map: dict[str, dict[str, Any]],
    balances: dict[str, dict[str, Any] | None],
    oracle: dict[str, Any],
    holder: dict[str, Any],
    previous_24h: dict[str, Any] | None,
    previous_holder: dict[str, Any] | None,
    captured_at: datetime,
) -> tuple[dict[str, Any], list[tuple[dict[str, Any], dict[str, Any]]]]:
    asset_pools: list[dict[str, Any]] = []
    pool_records: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for registry_pool in pools:
        address = registry_pool["pool_address"]
        pool = provider_pool_data.get(address)
        price = price_for_asset_in_pool(asset, pool)
        liquidity = _decimal(pool.get("liquidity_usd")) if pool else None
        volume = _decimal(pool.get("volume_24h_usd")) if pool else None
        mapping = vault_map.get(address)
        reserve_a = _reserve_for(
            mapping, balances, "vault_a", "mint_a", "decimals_a"
        )
        reserve_b = _reserve_for(
            mapping, balances, "vault_b", "mint_b", "decimals_b"
        )
        base_reserve = quote_reserve = dominance = None
        if pool and mapping:
            if mapping.get("mint_a") == pool.get("base_mint_address"):
                base_reserve, quote_reserve = reserve_a, reserve_b
            elif mapping.get("mint_b") == pool.get("base_mint_address"):
                base_reserve, quote_reserve = reserve_b, reserve_a
            if base_reserve is not None and quote_reserve is not None:
                dominance = compute_dominance_pct(
                    base_reserve,
                    quote_reserve,
                    pool.get("base_price_usd"),
                    pool.get("quote_price_usd"),
                )
        pool_observation = {
            "price_usd": price,
            "liquidity_usd": liquidity,
        }
        asset_pools.append(pool_observation)
        pool_records.append(
            (
                registry_pool,
                {
                    "base_reserve": base_reserve,
                    "quote_reserve": quote_reserve,
                    "dominance_pct": dominance,
                    "liquidity_usd": liquidity,
                    "volume_24h_usd": volume,
                    "price_usd": price,
                    "source": (
                        "coingecko_onchain+helius_rpc"
                        if base_reserve is not None and quote_reserve is not None
                        else "coingecko_onchain"
                    ),
                },
            )
        )

    dex_price = liquidity_weighted_dex_price(asset_pools)
    known_liquidities = [
        _decimal(pool.get("liquidity_usd"))
        for pool in asset_pools
        if _decimal(pool.get("liquidity_usd")) is not None
    ]
    total_liquidity = sum(known_liquidities, Decimal(0)) if known_liquidities else None
    prior_liquidity = (
        _decimal(previous_24h.get("total_liquidity_usd"))
        if previous_24h
        else None
    )
    liquidity_change = None
    if (
        total_liquidity is not None
        and prior_liquidity is not None
        and prior_liquidity > 0
    ):
        liquidity_change = (total_liquidity - prior_liquidity) / prior_liquidity * 100

    oracle_price = _decimal(oracle.get("oracle_price_usd"))
    spread = None
    if dex_price is not None and oracle_price is not None and oracle_price != 0:
        spread = abs(dex_price - oracle_price) / abs(oracle_price) * 100

    dominance_values = [
        data["dominance_pct"]
        for _, data in pool_records
        if data["dominance_pct"] is not None
    ]
    holder_share = _decimal(holder.get("top10_holder_share_pct"))
    prior_holder_share = (
        _decimal(previous_holder.get("top10_holder_share_pct"))
        if previous_holder
        else None
    )
    holder_delta = (
        holder_share - prior_holder_share
        if holder_share is not None and prior_holder_share is not None
        else None
    )
    return (
        {
            "captured_at": captured_at,
            "dex_price_usd": dex_price,
            "oracle_price_usd": oracle_price,
            "oracle_confidence_usd": _decimal(oracle.get("oracle_confidence_usd")),
            "oracle_age_sec": oracle.get("oracle_age_sec"),
            "dex_oracle_spread_pct": spread,
            "total_liquidity_usd": total_liquidity,
            "liquidity_24h_change_pct": liquidity_change,
            "worst_pool_dominance_pct": (
                max(dominance_values) if dominance_values else None
            ),
            "worst_pool_zscore": None,
            "top10_holder_share_pct": holder_share,
            "top10_holder_delta_pts": holder_delta,
            "signal_scores_json": {},
            "peg_health_score": None,
            "status": "Unknown",
        },
        pool_records,
    )


def run_collection() -> dict[str, Any]:
    load_dotenv(ROOT / ".env", override=False)
    registry = _load_registry()
    assets = [asset for asset in registry["assets"] if asset.get("is_active")]
    pools = [
        pool
        for asset in assets
        for pool in asset.get("pools", [])
        if isinstance(pool.get("pool_address"), str)
    ]
    unique_pools = {
        pool["pool_address"]: pool
        for pool in pools
    }
    started_at = datetime.now(timezone.utc)
    connection = open_connection()
    run_id: int | None = None
    try:
        run_id = insert_collector_run(connection, started_at)
        asset_ids, pool_ids = _fetch_registry_ids(connection)
        connection.commit()
        missing_assets = sorted(set(asset["symbol"] for asset in assets) - set(asset_ids))
        if missing_assets:
            raise RuntimeError(f"Active stablecoins missing from Supabase: {', '.join(missing_assets)}")

        with CoinGeckoClient(os.getenv("COINGECKO_API_KEY")) as coingecko:
            cg_data, raw_logs = coingecko.fetch_all(assets, list(unique_pools.values()))
        provider_pool_data = cg_data["pools"]
        pool_tokens = {
            address: pool
            for address, pool in provider_pool_data.items()
            if pool is not None
        }
        rpc_url = os.getenv("SOLANA_RPC_URL", "").strip()
        if rpc_url:
            vault_map, vault_logs = discover_pool_vaults(
                list(unique_pools.values()),
                rpc_url,
                pool_tokens=pool_tokens,
                output_path=VAULTS_PATH,
                connection=connection,
            )
            connection.commit()
            raw_logs.extend(vault_logs)
            balances, balance_logs = fetch_vault_balances(vault_map, rpc_url)
            raw_logs.extend(balance_logs)
        else:
            logger.warning("SOLANA_RPC_URL is not configured; vault observations are unavailable.")
            vault_map = {
                address: {
                    "pool_address": address,
                    "vault_a": None,
                    "mint_a": None,
                    "decimals_a": None,
                    "vault_b": None,
                    "mint_b": None,
                    "decimals_b": None,
                }
                for address in unique_pools
            }
            save_pool_vaults(vault_map, path=VAULTS_PATH)
            balances = {}
            raw_logs.append(
                {
                    "source": "helius",
                    "endpoint": "rpc/configuration",
                    "http_status": None,
                    "fetched_at": datetime.now(timezone.utc),
                    "payload_json": {"error": "SOLANA_RPC_URL_not_configured"},
                }
            )

        with PythClient(os.getenv("PYTH_API_KEY")) as pyth:
            oracle_data, pyth_logs = pyth.fetch_all(assets)
        raw_logs.extend(pyth_logs)
        captured_at = datetime.now(timezone.utc)
        snapshots: list[tuple[dict[str, Any], int, dict[str, Any], list[Any]]] = []
        errors: list[str] = []
        for asset in assets:
            symbol = asset["symbol"]
            if symbol not in asset_ids:
                errors.append(f"{symbol}: missing database registry row")
                continue
            previous_24h = get_previous_asset_snapshot(
                connection,
                asset_ids[symbol],
                before=captured_at - timedelta(hours=23),
                after=captured_at - timedelta(hours=25),
            )
            previous_holder = get_previous_asset_snapshot(
                connection,
                asset_ids[symbol],
                before=captured_at,
                after=captured_at - timedelta(hours=1),
            )
            holder = cg_data["assets"].get(symbol, {})
            snapshot, pool_records = _compute_metrics(
                asset,
                asset.get("pools", []),
                provider_pool_data,
                vault_map,
                balances,
                oracle_data.get(symbol, {}),
                holder,
                previous_24h,
                previous_holder,
                captured_at,
            )
            snapshots.append((asset, asset_ids[symbol], snapshot, pool_records))

            source_status = holder.get("source_status", {})
            if source_status.get("token_price") != 200:
                errors.append(f"{symbol}: CoinGecko token price unavailable")
            if snapshot["dex_price_usd"] is None:
                errors.append(f"{symbol}: no current DEX price from tracked pools")
            if asset.get("pyth_feed_id") and oracle_data.get(symbol, {}).get("oracle_price_usd") is None:
                errors.append(f"{symbol}: Pyth oracle observation unavailable")
            if holder.get("top10_holder_share_pct") is None:
                errors.append(f"{symbol}: CoinGecko top-holder observation unavailable")
            if not rpc_url:
                errors.append(f"{symbol}: Helius vault source unavailable")
            asset_pool_addresses = [
                pool["pool_address"] for pool in asset.get("pools", [])
            ]
            unresolved_pools = sum(
                not (
                    vault_map.get(address, {}).get("vault_a")
                    and vault_map.get(address, {}).get("vault_b")
                )
                for address in asset_pool_addresses
            )
            if unresolved_pools:
                errors.append(
                    f"{symbol}: {unresolved_pools}/{len(asset_pool_addresses)} "
                    "tracked pool vault pairs unresolved"
                )

        db_pool_ids = pool_ids
        connection.commit()
        with connection.transaction():
            insert_raw_api_logs(connection, run_id=run_id, records=raw_logs)
            for asset, stablecoin_id, snapshot, pool_records in snapshots:
                for registry_pool, pool_data in pool_records:
                    pool_id = db_pool_ids.get(
                        (asset["symbol"], registry_pool["pool_address"])
                    )
                    if pool_id is None:
                        errors.append(
                            f"{asset['symbol']}: pool association missing from Supabase"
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
                    top_holders_json=cg_data["assets"][asset["symbol"]].get(
                        "top_holders_json"
                    ),
                )
                insert_asset_snapshot(
                    connection,
                    run_id=run_id,
                    stablecoin_id=stablecoin_id,
                    snapshot=snapshot,
                )

        status = "partial" if errors else "succeeded"
        completed_at = datetime.now(timezone.utc)
        complete_collector_run(
            connection,
            run_id,
            completed_at=completed_at,
            status=status,
            assets_processed=len(snapshots),
            error_summary="; ".join(dict.fromkeys(errors)) if errors else None,
        )
        logger.info(
            "Collection run %s completed with status=%s and assets_processed=%s.",
            run_id,
            status,
            len(snapshots),
        )
        return {
            "run_id": run_id,
            "status": status,
            "started_at": started_at.isoformat(),
            "completed_at": completed_at.isoformat(),
            "assets_processed": len(snapshots),
            "snapshots": {
                asset["symbol"]: snapshot
                for asset, _, snapshot, _ in snapshots
            },
            "resolved_vault_pools": sum(
                1
                for mapping in vault_map.values()
                if mapping.get("vault_a") and mapping.get("vault_b")
            ),
            "errors": list(dict.fromkeys(errors)),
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
        logger.info(
            "%s: dex_price_usd=%s total_liquidity_usd=%s",
            symbol,
            snapshot["dex_price_usd"],
            snapshot["total_liquidity_usd"],
        )
    logger.info(
        "Resolved pool vaults: %s; final status: %s",
        result["resolved_vault_pools"],
        result["status"],
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
