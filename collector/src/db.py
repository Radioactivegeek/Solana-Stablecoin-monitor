"""Shared Supabase connection and collector persistence helpers."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import quote, unquote, urlsplit, urlunsplit

import psycopg
from dotenv import load_dotenv
from psycopg.conninfo import conninfo_to_dict
from psycopg.sql import SQL, Identifier
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parents[2]
MAX_RAW_PAYLOAD_BYTES = 100_000
ASSET_SNAPSHOT_COLUMNS = (
    "run_id",
    "stablecoin_id",
    "captured_at",
    "dex_price_usd",
    "oracle_price_usd",
    "oracle_confidence_usd",
    "oracle_age_sec",
    "dex_oracle_spread_pct",
    "total_liquidity_usd",
    "liquidity_24h_change_pct",
    "worst_pool_dominance_pct",
    "worst_pool_zscore",
    "top10_holder_share_pct",
    "top10_holder_delta_pts",
    "signal_scores_json",
    "peg_health_score",
    "status",
)


def build_connection_string() -> str:
    """Load DATABASE_URL_SESSION and normalize URL credentials without logging them."""
    load_dotenv(ROOT / ".env", override=False)
    dsn = os.environ.get("DATABASE_URL_SESSION", "").strip()
    if not dsn:
        raise RuntimeError(
            "DATABASE_URL_SESSION is missing; configure the Supabase Session Pooler URL in root .env."
        )

    try:
        parsed = urlsplit(dsn)
        if parsed.scheme in {"postgres", "postgresql"}:
            port = str(parsed.port or "5432")
            has_required_parts = bool(
                parsed.hostname and parsed.username and parsed.path.strip("/")
            )
            if has_required_parts:
                username = quote(unquote(parsed.username or ""), safe="")
                password = quote(unquote(parsed.password or ""), safe="")
                auth = (
                    f"{username}:{password}@"
                    if parsed.password is not None
                    else f"{username}@"
                )
                host = parsed.hostname or ""
                if ":" in host and not host.startswith("["):
                    host = f"[{host}]"
                netloc = f"{auth}{host}"
                if parsed.port is not None:
                    netloc += f":{parsed.port}"
                dsn = urlunsplit(
                    (parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment)
                )
        else:
            options = conninfo_to_dict(dsn)
            port = options.get("port", "5432")
            has_required_parts = bool(
                options.get("host") and options.get("dbname") and options.get("user")
            )
    except (psycopg.ProgrammingError, ValueError) as exc:
        raise RuntimeError(
            "DATABASE_URL_SESSION is not a valid PostgreSQL connection string."
        ) from exc

    if port != "5432":
        raise RuntimeError(
            "DATABASE_URL_SESSION must use the Supabase Session Pooler on port 5432."
        )
    if not has_required_parts:
        raise RuntimeError(
            "DATABASE_URL_SESSION must include host, database, and user."
        )
    return dsn


def open_connection() -> psycopg.Connection[Any]:
    """Open a TLS-required connection to the Supabase session pooler."""
    return psycopg.connect(
        build_connection_string(),
        connect_timeout=15,
        sslmode="require",
    )


def sanitize_log_endpoint(endpoint: Any) -> str:
    """Keep endpoint paths auditable without query, fragment, or URL credentials."""
    value = str(endpoint or "").strip()
    parsed = urlsplit(value)
    if parsed.scheme and parsed.netloc:
        host = parsed.hostname or ""
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        try:
            port = parsed.port
        except ValueError:
            port = None
        netloc = f"{host}:{port}" if port is not None else host
        return urlunsplit((parsed.scheme, netloc, parsed.path or "/", "", ""))
    return value.split("?", 1)[0].split("#", 1)[0]


def scrub_raw_api_log_endpoints(
    connection: psycopg.Connection[Any],
) -> int:
    """One-time-safe cleanup of stored endpoint query strings and URL credentials."""
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, endpoint
            FROM raw_api_logs
            WHERE endpoint LIKE '%?%'
               OR endpoint LIKE '%#%'
               OR endpoint LIKE '%://%@%'
            """
        )
        dirty = cursor.fetchall()
        if dirty:
            cursor.executemany(
                "UPDATE raw_api_logs SET endpoint = %s WHERE id = %s",
                [
                    (sanitize_log_endpoint(endpoint), row_id)
                    for row_id, endpoint in dirty
                ],
            )
    return len(dirty)


def get_recent_asset_snapshots(
    connection: psycopg.Connection[Any],
    stablecoin_id: int,
    *,
    before: datetime,
    limit: int = 48,
) -> list[dict[str, Any]]:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT captured_at, status, peg_health_score, signal_scores_json,
                   dex_price_usd, liquidity_24h_change_pct,
                   top10_holder_share_pct, top10_holder_delta_pts
            FROM asset_snapshots
            WHERE stablecoin_id = %s AND captured_at < %s
            ORDER BY captured_at DESC
            LIMIT %s
            """,
            (stablecoin_id, before, limit),
        )
        rows = cursor.fetchall()
    return [
        {
            "captured_at": row[0],
            "status": row[1],
            "peg_health_score": row[2],
            "signal_scores_json": row[3],
            "dex_price_usd": row[4],
            "liquidity_24h_change_pct": row[5],
            "top10_holder_share_pct": row[6],
            "top10_holder_delta_pts": row[7],
        }
        for row in rows
    ]


def get_latest_asset_snapshot_state(
    connection: psycopg.Connection[Any],
    stablecoin_id: int,
    *,
    before: datetime,
) -> dict[str, Any] | None:
    snapshots = get_recent_asset_snapshots(
        connection, stablecoin_id, before=before, limit=1
    )
    return snapshots[0] if snapshots else None


def get_pool_dominance_history(
    connection: psycopg.Connection[Any],
    pool_ids: Iterable[int],
    *,
    before: datetime,
    limit: int = 48,
) -> dict[int, list[dict[str, Any]]]:
    ids = list(set(pool_ids))
    if not ids:
        return {}
    with connection.cursor() as cursor:
        cursor.execute(
            """
            WITH hourly AS (
                SELECT pool_id, captured_at, dominance_pct,
                       ROW_NUMBER() OVER (
                           PARTITION BY pool_id, DATE_TRUNC('hour', captured_at)
                           ORDER BY captured_at DESC
                       ) AS hour_rank
                FROM pool_snapshots
                WHERE pool_id = ANY(%s)
                  AND captured_at < %s
                  AND dominance_pct IS NOT NULL
            ),
            ranked AS (
                SELECT pool_id, captured_at, dominance_pct,
                       ROW_NUMBER() OVER (
                           PARTITION BY pool_id ORDER BY captured_at DESC
                       ) AS observation_rank
                FROM hourly
                WHERE hour_rank = 1
            )
            SELECT pool_id, captured_at, dominance_pct
            FROM ranked
            WHERE observation_rank <= %s
            ORDER BY pool_id, captured_at
            """,
            (ids, before, limit),
        )
        rows = cursor.fetchall()
    histories: dict[int, list[dict[str, Any]]] = {pool_id: [] for pool_id in ids}
    for pool_id, captured_at, dominance_pct in rows:
        history = histories[pool_id]
        if len(history) < limit:
            history.append(
                {"captured_at": captured_at, "dominance_pct": dominance_pct}
            )
    return histories


def insert_collector_run(
    connection: psycopg.Connection[Any], started_at: datetime
) -> int:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO collector_runs (started_at, status, assets_processed)
            VALUES (%s, 'running', 0)
            RETURNING id
            """,
            (started_at,),
        )
        run_id = cursor.fetchone()[0]
    connection.commit()
    return run_id


def complete_collector_run(
    connection: psycopg.Connection[Any],
    run_id: int,
    *,
    completed_at: datetime,
    status: str,
    assets_processed: int,
    error_summary: str | None,
) -> None:
    if status not in {"succeeded", "partial", "failed"}:
        raise ValueError(f"Unsupported collector run status: {status}")
    safe_error = error_summary[:1000] if error_summary else None
    with connection.cursor() as cursor:
        cursor.execute(
            """
            UPDATE collector_runs
            SET completed_at = %s,
                status = %s,
                assets_processed = %s,
                error_summary = %s
            WHERE id = %s
            """,
            (completed_at, status, assets_processed, safe_error, run_id),
        )
        if cursor.rowcount != 1:
            raise RuntimeError("Collector run row disappeared before completion.")
    connection.commit()


def get_previous_asset_snapshot(
    connection: psycopg.Connection[Any],
    stablecoin_id: int,
    *,
    before: datetime,
    after: datetime,
) -> dict[str, Any] | None:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT captured_at, total_liquidity_usd, top10_holder_share_pct,
                   signal_scores_json
            FROM asset_snapshots
            WHERE stablecoin_id = %s
              AND captured_at <= %s
              AND captured_at >= %s
            ORDER BY captured_at DESC
            LIMIT 1
            """,
            (stablecoin_id, before, after),
        )
        row = cursor.fetchone()
    if row is None:
        return None
    signal_json = row[3] if isinstance(row[3], dict) else {}
    return {
        "captured_at": row[0],
        "total_liquidity_usd": row[1],
        "top10_holder_share_pct": row[2],
        "signal_scores_json": signal_json,
        "methodology_version": signal_json.get("methodology_version"),
    }


def get_previous_holder_snapshot(
    connection: psycopg.Connection[Any],
    stablecoin_id: int,
    *,
    before: datetime,
    after: datetime,
) -> dict[str, Any] | None:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT captured_at, top10_share_pct
            FROM holder_snapshots
            WHERE stablecoin_id = %s
              AND captured_at <= %s
              AND captured_at >= %s
              AND top10_share_pct IS NOT NULL
            ORDER BY captured_at DESC
            LIMIT 1
            """,
            (stablecoin_id, before, after),
        )
        row = cursor.fetchone()
    if row is None:
        return None
    return {"captured_at": row[0], "top10_holder_share_pct": row[1]}


def insert_asset_snapshot(
    connection: psycopg.Connection[Any],
    *,
    run_id: int,
    stablecoin_id: int,
    snapshot: dict[str, Any],
) -> None:
    values = {
        **snapshot,
        "run_id": run_id,
        "stablecoin_id": stablecoin_id,
        "signal_scores_json": Jsonb(snapshot.get("signal_scores_json") or {}),
    }
    columns = ASSET_SNAPSHOT_COLUMNS
    placeholders = ", ".join(["%s"] * len(columns))
    query = (
        f"INSERT INTO asset_snapshots ({', '.join(columns)}) "
        f"VALUES ({placeholders})"
    )
    with connection.cursor() as cursor:
        cursor.execute(query, tuple(values.get(column) for column in columns))


def insert_pool_snapshot(
    connection: psycopg.Connection[Any],
    *,
    run_id: int,
    pool_id: int,
    captured_at: datetime,
    pool_data: dict[str, Any],
) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO pool_snapshots (
                run_id, pool_id, captured_at, base_reserve, quote_reserve,
                dominance_pct, liquidity_usd, volume_24h_usd, price_usd, source
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                run_id,
                pool_id,
                captured_at,
                pool_data.get("base_reserve"),
                pool_data.get("quote_reserve"),
                pool_data.get("dominance_pct"),
                pool_data.get("liquidity_usd"),
                pool_data.get("volume_24h_usd"),
                pool_data.get("price_usd"),
                pool_data.get("source") or "coingecko_onchain",
            ),
        )


def insert_holder_snapshot(
    connection: psycopg.Connection[Any],
    *,
    run_id: int,
    stablecoin_id: int,
    captured_at: datetime,
    top10_share_pct: Any,
    top_holders_json: Any,
) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO holder_snapshots (
                run_id, stablecoin_id, captured_at, top10_share_pct, top_holders_json
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                run_id,
                stablecoin_id,
                captured_at,
                top10_share_pct,
                Jsonb(top_holders_json) if top_holders_json is not None else None,
            ),
        )


def insert_raw_api_logs(
    connection: psycopg.Connection[Any],
    *,
    run_id: int,
    records: Iterable[dict[str, Any]],
) -> int:
    rows = []
    for record in records:
        payload = record.get("payload_json")
        if payload is not None:
            encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=True)
            if len(encoded.encode("utf-8")) > MAX_RAW_PAYLOAD_BYTES:
                payload = {"truncated": True, "original_bytes_at_least": len(encoded)}
        rows.append(
            (
                run_id,
                record["source"],
                sanitize_log_endpoint(record["endpoint"]),
                record.get("http_status"),
                record["fetched_at"],
                Jsonb(payload) if payload is not None else None,
            )
        )
    if not rows:
        return 0
    with connection.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO raw_api_logs (
                run_id, source, endpoint, http_status, fetched_at, payload_json
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            rows,
        )
    return len(rows)


def update_pool_vault_metadata(
    connection: psycopg.Connection[Any],
    *,
    pool_address: str,
    mapping: dict[str, Any],
) -> int:
    """Update allowlisted optional pool metadata columns when a deployment has them."""
    optional_columns = (
        "vault_a",
        "mint_a",
        "decimals_a",
        "vault_b",
        "mint_b",
        "decimals_b",
    )
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = 'pools'
              AND column_name = ANY(%s)
            """,
            (list(optional_columns),),
        )
        available = {row[0] for row in cursor.fetchall()}
        selected = [column for column in optional_columns if column in available]
        if not selected:
            return 0
        assignments = SQL(", ").join(
            SQL("{} = %s").format(Identifier(column)) for column in selected
        )
        query = SQL("UPDATE pools SET {} WHERE pool_address = %s").format(
            assignments
        )
        parameters = [mapping.get(column) for column in selected]
        parameters.append(pool_address)
        cursor.execute(query, parameters)
        return cursor.rowcount
