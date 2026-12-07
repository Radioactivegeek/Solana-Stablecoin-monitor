"""Idempotently upsert the verified probe registry into Supabase."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import psycopg
from db import ROOT, open_connection

REGISTRY_PATH = ROOT / "collector" / "config" / "registry.json"
EXPECTED_SYMBOLS = {"USDC", "USDT", "PYUSD", "USDS", "USDG", "USDe", "USD1"}


def load_registry() -> list[dict[str, Any]]:
    try:
        document = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Unable to read registry file: {REGISTRY_PATH}") from exc

    assets = document.get("assets") if isinstance(document, dict) else None
    if not isinstance(assets, list):
        raise RuntimeError("Registry must contain an assets list.")
    symbols = [asset.get("symbol") for asset in assets if isinstance(asset, dict)]
    if set(symbols) != EXPECTED_SYMBOLS or len(symbols) != len(EXPECTED_SYMBOLS):
        raise RuntimeError("Registry must contain each of the seven target symbols exactly once.")

    for asset in assets:
        verified = asset.get("mint_verified") is True
        if asset.get("is_active") and not verified:
            raise RuntimeError(
                f"{asset.get('symbol')} is active but has no verified mint."
            )
        if not verified and (
            asset.get("mint_address") is not None or asset.get("decimals") is not None
        ):
            raise RuntimeError(
                f"{asset.get('symbol')} has unverified mint details; clear them before seeding."
            )
        if verified and (
            not isinstance(asset.get("mint_address"), str)
            or not isinstance(asset.get("decimals"), int)
        ):
            raise RuntimeError(
                f"{asset.get('symbol')} is marked verified without a mint and decimals."
            )
        if not isinstance(asset.get("pools"), list):
            raise RuntimeError(f"{asset.get('symbol')} pools must be a list.")
        if not verified and asset["pools"]:
            raise RuntimeError(
                f"{asset.get('symbol')} has pools attached to an unverified mint."
            )
    return assets


def seed() -> tuple[int, int, int]:
    assets = load_registry()
    verified_count = sum(asset.get("mint_verified") is True for asset in assets)
    pool_count = 0

    with open_connection() as connection:
        with connection.cursor() as cursor:
            for asset in assets:
                cursor.execute(
                    """
                    INSERT INTO stablecoins (
                        symbol, name, mint_address, decimals, coingecko_id, pyth_feed_id,
                        mint_authority_active, freeze_authority_active, is_active
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (symbol) DO UPDATE SET
                        name = EXCLUDED.name,
                        mint_address = EXCLUDED.mint_address,
                        decimals = EXCLUDED.decimals,
                        coingecko_id = EXCLUDED.coingecko_id,
                        pyth_feed_id = EXCLUDED.pyth_feed_id,
                        mint_authority_active = EXCLUDED.mint_authority_active,
                        freeze_authority_active = EXCLUDED.freeze_authority_active,
                        is_active = EXCLUDED.is_active
                    RETURNING id
                    """,
                    (
                        asset["symbol"],
                        asset["name"],
                        asset.get("mint_address") if asset.get("mint_verified") else None,
                        asset.get("decimals") if asset.get("mint_verified") else None,
                        asset.get("coingecko_id"),
                        asset.get("pyth_feed_id"),
                        asset.get("mint_authority_active"),
                        asset.get("freeze_authority_active"),
                        asset.get("is_active") is True and asset.get("mint_verified") is True,
                    ),
                )
                stablecoin_id = cursor.fetchone()[0]

                for pool in asset.get("pools", []):
                    address = pool.get("pool_address")
                    if not isinstance(address, str) or not address:
                        continue
                    cursor.execute(
                        """
                        INSERT INTO pools (
                            stablecoin_id, pool_address, dex_name, base_symbol, quote_symbol,
                            is_canary_pool
                        )
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (stablecoin_id, pool_address) DO UPDATE SET
                            dex_name = EXCLUDED.dex_name,
                            base_symbol = EXCLUDED.base_symbol,
                            quote_symbol = EXCLUDED.quote_symbol,
                            is_canary_pool = EXCLUDED.is_canary_pool
                        """,
                        (
                            stablecoin_id,
                            address,
                            pool.get("dex_name"),
                            pool.get("base_symbol"),
                            pool.get("quote_symbol"),
                            pool.get("is_canary_pool") is True,
                        ),
                    )
                    pool_count += 1

            cursor.execute(
                """
                SELECT count(*)
                FROM stablecoins
                WHERE symbol = ANY(%s)
                """,
                (sorted(EXPECTED_SYMBOLS),),
            )
            stablecoin_count = cursor.fetchone()[0]
            cursor.execute(
                """
                SELECT count(*)
                FROM pools p
                JOIN stablecoins s ON s.id = p.stablecoin_id
                WHERE s.symbol = ANY(%s)
                """,
                (sorted(EXPECTED_SYMBOLS),),
            )
            seeded_pool_count = cursor.fetchone()[0]

    return stablecoin_count, verified_count, seeded_pool_count


def main() -> int:
    try:
        stablecoin_count, verified_count, pool_count = seed()
    except Exception as exc:
        message = str(exc) if isinstance(exc, RuntimeError) else "Database operation failed."
        print(f"Registry seed failed ({type(exc).__name__}): {message}", file=sys.stderr)
        return 1

    print(f"Stablecoin rows present: {stablecoin_count}")
    print(f"Verified active candidates in registry: {verified_count}")
    print(f"Pool rows present for target assets: {pool_count}")
    if verified_count < len(EXPECTED_SYMBOLS):
        print(
            "Warning: unresolved assets were seeded inactive with null mint/decimals; "
            "no unverified token or pool was promoted."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
