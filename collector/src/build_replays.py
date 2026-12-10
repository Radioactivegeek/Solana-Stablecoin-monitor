"""Build auditable Solana event replays from recorded OHLCV and collector data."""

from __future__ import annotations

import json
import math
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from alerts import ALERT_COOLDOWN, should_emit_alert
from coingecko_client import CoinGeckoClient
from db import open_connection
from scoring import METHODOLOGY_VERSION, score_snapshot

ROOT = Path(__file__).resolve().parents[2]
REGISTRY_PATH = ROOT / "collector" / "config" / "registry.json"
POOL_VAULTS_PATH = ROOT / "collector" / "config" / "pool_vaults.json"
OUTPUT_PATHS = (
    ROOT / "collector" / "data" / "replays" / "replays.json",
    ROOT / "web" / "src" / "data" / "replays.json",
)
ATTRIBUTION = "Data by CoinGecko API"
MIN_HISTORY = timedelta(days=40)
MIN_HOURLY_CANDLES = 960
EPISODE_HALF_WINDOW = timedelta(hours=12)
MAX_HISTORICAL_EPISODES = 3
MAX_LIVE_POINTS = 48
LIVE_LOOKBACK = timedelta(days=14)


def _finite_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _utc_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    try:
        parsed = datetime.fromtimestamp(int(value), tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    return parsed


def parse_ohlcv_payload(payload: Any) -> list[dict[str, Any]]:
    """Parse provider candles without filling or inferring any missing values."""
    data = payload.get("data") if isinstance(payload, dict) else None
    attributes = data.get("attributes") if isinstance(data, dict) else None
    raw_candles = attributes.get("ohlcv_list") if isinstance(attributes, dict) else None
    if not isinstance(raw_candles, list):
        return []

    observations: list[dict[str, Any]] = []
    for candle in raw_candles:
        if not isinstance(candle, (list, tuple)) or len(candle) < 6:
            continue
        captured_at = _utc_datetime(candle[0])
        open_usd, high_usd, low_usd, close_usd = (
            _finite_number(value) for value in candle[1:5]
        )
        volume_usd = _finite_number(candle[5])
        if (
            captured_at is None
            or any(value is None or value <= 0 for value in (open_usd, high_usd, low_usd, close_usd))
        ):
            continue
        observations.append(
            {
                "captured_at": captured_at,
                "open_usd": open_usd,
                "high_usd": high_usd,
                "low_usd": low_usd,
                "close_usd": close_usd,
                "volume_usd": volume_usd,
                "price_source": "coingecko_onchain_hourly_ohlcv",
            }
        )
    observations.sort(key=lambda observation: observation["captured_at"])
    return observations


def verified_stable_pool_candidates(
    registry: dict[str, Any],
    vault_registry: dict[str, Any],
) -> list[dict[str, Any]]:
    """Use only allowlisted pools whose two configured mints are verified stables."""
    assets = [
        asset
        for asset in registry.get("assets", [])
        if isinstance(asset, dict)
        and asset.get("is_active") is True
        and asset.get("mint_verified") is True
        and isinstance(asset.get("mint_address"), str)
    ]
    verified_mints = {asset["mint_address"] for asset in assets}
    verified_symbols = {str(asset.get("symbol", "")).upper() for asset in assets}
    vault_pools = vault_registry.get("pools", {})
    if not isinstance(vault_pools, dict):
        return []

    candidates: list[dict[str, Any]] = []
    for asset in assets:
        for pool in asset.get("pools", []):
            if not isinstance(pool, dict):
                continue
            address = pool.get("pool_address")
            base_symbol = str(pool.get("base_symbol") or "").upper()
            quote_symbol = str(pool.get("quote_symbol") or "").upper()
            vault_entry = vault_pools.get(address)
            if (
                not isinstance(address, str)
                or not isinstance(vault_entry, dict)
                or base_symbol not in verified_symbols
                or quote_symbol not in verified_symbols
                or asset["symbol"].upper() not in {base_symbol, quote_symbol}
            ):
                continue
            pair_mints = {vault_entry.get("mint_a"), vault_entry.get("mint_b")}
            if None in pair_mints or not pair_mints.issubset(verified_mints):
                continue
            token_side = "base" if asset["symbol"].upper() == base_symbol else "quote"
            candidates.append(
                {
                    "symbol": asset["symbol"],
                    "name": asset.get("name"),
                    "mint_address": asset["mint_address"],
                    "pool_address": address,
                    "dex_name": pool.get("dex_name"),
                    "base_symbol": base_symbol,
                    "quote_symbol": quote_symbol,
                    "token_side": token_side,
                    "liquidity_usd": _finite_number(pool.get("liquidity_usd")),
                }
            )
    return candidates


def has_minimum_history(observations: list[dict[str, Any]]) -> bool:
    return (
        len(observations) >= MIN_HOURLY_CANDLES
        and observations[-1]["captured_at"] - observations[0]["captured_at"] >= MIN_HISTORY
    )


def _candle_extreme(observation: dict[str, Any]) -> tuple[float, float]:
    prices = [
        observation.get("open_usd"),
        observation.get("high_usd"),
        observation.get("low_usd"),
        observation.get("close_usd"),
    ]
    valid = [price for price in prices if isinstance(price, (int, float))]
    extreme = max(valid, key=lambda price: abs(price - 1.0))
    deviation = abs(extreme - 1.0) * 100
    high = observation.get("high_usd")
    low = observation.get("low_usd")
    intrabar_range = (
        (high - low) / observation["close_usd"] * 100
        if isinstance(high, (int, float))
        and isinstance(low, (int, float))
        and observation.get("close_usd")
        else 0.0
    )
    return deviation, intrabar_range


def select_historical_episodes(
    series: list[dict[str, Any]],
    *,
    limit: int = MAX_HISTORICAL_EPISODES,
) -> list[dict[str, Any]]:
    """Choose real, non-overlapping price-displacement windows across pool series."""
    candidates: list[dict[str, Any]] = []
    for item in series:
        observations = item["observations"]
        for observation in observations:
            deviation, intrabar_range = _candle_extreme(observation)
            if deviation < 0.1 and intrabar_range < 0.2:
                continue
            candidates.append(
                {
                    **item,
                    "peak_at": observation["captured_at"],
                    "peak_deviation_pct": deviation,
                    "peak_intrabar_range_pct": intrabar_range,
                }
            )
    candidates.sort(
        key=lambda item: (
            item["peak_deviation_pct"],
            item["peak_intrabar_range_pct"],
        ),
        reverse=True,
    )

    selected: list[dict[str, Any]] = []
    for candidate in candidates:
        if any(
            existing["symbol"] == candidate["symbol"]
            and existing["pool_address"] == candidate["pool_address"]
            and abs((existing["peak_at"] - candidate["peak_at"]).total_seconds()) < 24 * 3600
            for existing in selected
        ):
            continue
        start = candidate["peak_at"] - EPISODE_HALF_WINDOW
        end = candidate["peak_at"] + EPISODE_HALF_WINDOW
        candidate["window_observations"] = [
            observation
            for observation in candidate["observations"]
            if start <= observation["captured_at"] <= end
        ]
        if candidate["window_observations"]:
            selected.append(candidate)
        if len(selected) >= limit:
            break
    return selected


def _iso(value: datetime | None) -> str | None:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if value else None


def _alert_reason(signal_json: dict[str, Any]) -> str:
    signals = signal_json.get("signals", {})
    if not isinstance(signals, dict):
        return "aggregate health score threshold"
    reasons = [
        name.replace("_", " ")
        for name, signal in signals.items()
        if isinstance(signal, dict)
        and signal.get("available") is True
        and signal.get("tier") in {"Warning", "Critical"}
    ]
    return ", ".join(reasons) if reasons else "aggregate health score threshold"


def run_replay(
    *,
    replay_id: str,
    symbol: str,
    name: str,
    source: str,
    pool_address: str | None,
    dex_name: str | None,
    observations: list[dict[str, Any]],
    scope_note: str,
    data_scope: str,
    historical_ohlcv: bool,
    asset_meta: dict[str, Any] | None = None,
    expected_interval_minutes: float | None = None,
) -> dict[str, Any]:
    """Run timestamp-ordered observations through production scoring and alert rules."""
    points: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []
    previous_score: dict[str, Any] | None = None
    latest_alert_severity: str | None = None
    cooldown_until: datetime | None = None

    for observation in sorted(observations, key=lambda item: item["captured_at"]):
        captured_at = observation["captured_at"]
        inputs = dict(observation.get("_score_inputs", {}))
        if historical_ohlcv:
            inputs = {
                "captured_at": captured_at,
                "dex_price_usd": observation.get("close_usd"),
                "pool_observations": [],
                "worst_pool_dominance_pct": None,
                "liquidity_24h_change_pct": None,
                "dex_oracle_spread_pct": None,
                "oracle_age_sec": None,
                "oracle_heartbeat_sec": None,
                "top10_holder_share_pct": None,
                "top10_holder_delta_pts": None,
            }
        inputs["captured_at"] = captured_at
        scored = score_snapshot(
            inputs,
            now=captured_at,
            previous=previous_score,
            asset_meta=asset_meta,
        )
        status = scored["status"]
        signals = scored["signal_scores_json"]
        statuses = [status, *(point["status"] for point in reversed(points))]
        should_alert, escalation, consecutive = should_emit_alert(
            statuses,
            latest_alert_severity=latest_alert_severity,
            cooldown_until=cooldown_until,
            now=captured_at,
        )
        if should_alert:
            alert = {
                "triggered_at": _iso(captured_at),
                "status": status,
                "previous_status": points[-1]["status"] if points else None,
                "peg_health_score": scored["peg_health_score"],
                "trigger_reason": _alert_reason(signals),
                "consecutive_breaches": consecutive,
                "escalation_override": escalation,
                "delivery": "simulated eligibility; no notification was sent",
            }
            alerts.append(alert)
            latest_alert_severity = status
            cooldown_until = captured_at + ALERT_COOLDOWN

        point = {
            "captured_at": _iso(captured_at),
            "open_usd": observation.get("open_usd"),
            "high_usd": observation.get("high_usd"),
            "low_usd": observation.get("low_usd"),
            "close_usd": observation.get("close_usd", inputs.get("dex_price_usd")),
            "volume_usd": observation.get("volume_usd"),
            "price_source": observation.get("price_source", source),
            "peg_health_score": scored["peg_health_score"],
            "status": status,
            "signal_scores_json": signals,
            "collector_status": observation.get("collector_status"),
        }
        points.append(point)
        previous_score = {
            "captured_at": captured_at,
            "status": status,
            "peg_health_score": scored["peg_health_score"],
            "signal_scores_json": signals,
        }

    if not points:
        raise ValueError("A replay requires at least one valid observation.")
    interval_minutes = expected_interval_minutes or (60.0 if historical_ohlcv else 15.0)
    span_seconds = max(
        0.0,
        (
            datetime.fromisoformat(points[-1]["captured_at"].replace("Z", "+00:00"))
            - datetime.fromisoformat(points[0]["captured_at"].replace("Z", "+00:00"))
        ).total_seconds(),
    )
    expected_points = max(1, math.ceil(span_seconds / (interval_minutes * 60)) + 1)
    prices = [
        price
        for point in points
        for price in (point.get("open_usd"), point.get("high_usd"), point.get("low_usd"), point.get("close_usd"))
        if isinstance(price, (int, float)) and math.isfinite(price)
    ]
    scored_values = [
        point["peg_health_score"]
        for point in points
        if isinstance(point["peg_health_score"], (int, float))
    ]
    status_times = {
        status: next(
            (point["captured_at"] for point in points if point["status"] == status),
            None,
        )
        for status in ("Watch", "Warning", "Critical")
    }
    active_signals = set()
    unavailable_signals = set()
    for point in points:
        signal_map = point["signal_scores_json"].get("signals", {})
        if isinstance(signal_map, dict):
            for signal_name, signal in signal_map.items():
                if isinstance(signal, dict) and signal.get("available") is True:
                    active_signals.add(signal_name)
                else:
                    unavailable_signals.add(signal_name)

    if historical_ohlcv:
        mechanism_lesson = {
            "title": "Thin-Pool Volatility / Potential CLMM Liquidity Gap",
            "explanation": (
                "Observed hourly price displacement can be consistent with thin-pool volatility or a liquidity gap. "
                "This replay has OHLCV only; it does not establish pool reserves, CLMM tick state, or executable exit depth."
            ),
            "evidence_limit": (
                "Pool Skew, Liquidity Drop, Pyth Oracle Health, and Holder Concentration remain unavailable. "
                "Required pool evidence is missing, so the composite score and status remain Unknown."
            ),
        }
    elif {"pool_skew", "price_deviation"}.issubset(active_signals):
        mechanism_lesson = {
            "title": "Stable-Pool Skew & Peg-Price Divergence",
            "explanation": (
                "The stored capture includes both stable-pool reserve-skew and DEX price-deviation observations. "
                "This combination is a useful stress pattern for reviewing collateral marks and liquidation exit assumptions."
            ),
            "evidence_limit": (
                "Pyth Oracle Health is unavailable in this capture, so an oracle-lag mechanism cannot be confirmed. "
                "This is an economic risk case study, not evidence of an exploit or smart-contract defect."
            ),
        }
    else:
        mechanism_lesson = {
            "title": "Observed Signals & Evidence Limits",
            "explanation": (
                "Review the recorded signal set as a potential economic stress pattern, not as proof of a protocol failure."
            ),
            "evidence_limit": (
                "Only signals listed as active were observed; unavailable signals remain unknown and are not inferred."
            ),
        }

    return {
        "id": replay_id,
        "asset_symbol": symbol,
        "asset_name": name,
        "source": source,
        "pool_address": pool_address,
        "dex_name": dex_name,
        "data_scope": data_scope,
        "window_start": points[0]["captured_at"],
        "window_end": points[-1]["captured_at"],
        "peak_peg_deviation_pct": max(
            (abs(price - 1.0) * 100 for price in prices),
            default=None,
        ),
        "lowest_peg_health_score": min(scored_values) if scored_values else None,
        "first_watch_at": status_times["Watch"],
        "first_warning_at": status_times["Warning"],
        "first_critical_at": status_times["Critical"],
        "total_alerts_fired": len(alerts),
        "coverage": {
            "observed_points": len(points),
            "expected_points": expected_points,
            "expected_interval_minutes": interval_minutes,
            "coverage_pct": round(
                min(100.0, len(points) / expected_points * 100),
                2,
            ),
        },
        "active_signals": sorted(active_signals),
        "unavailable_signals": sorted(unavailable_signals),
        "signal_coverage_note": scope_note,
        "mechanism_lesson": mechanism_lesson,
        "methodology_version": METHODOLOGY_VERSION,
        "points": points,
        "alerts": alerts,
        "caveats": [
            "Episode windows are selected from observed price displacement or hourly range; they are not independently labelled market events.",
            "Alert markers are replayed eligibility decisions; no notification was sent.",
            "Missing observations and signal values remain null; no market values are interpolated or backfilled.",
        ],
    }


def _serialize_pool_ohlcv_candidate(
    candidate: dict[str, Any],
    client: CoinGeckoClient,
) -> dict[str, Any] | None:
    payload, _request_logs = client.fetch_pool_ohlcv(
        candidate["pool_address"],
        token_side=candidate["token_side"],
        limit=1000,
    )
    observations = parse_ohlcv_payload(payload)
    if not has_minimum_history(observations):
        return None
    return {
        **candidate,
        "observations": observations,
    }


def _fetch_historical_series(
    registry: dict[str, Any],
    vault_registry: dict[str, Any],
    client: CoinGeckoClient,
) -> list[dict[str, Any]]:
    candidates = verified_stable_pool_candidates(registry, vault_registry)
    candidates_by_asset: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for candidate in candidates:
        candidates_by_asset[candidate["symbol"]].append(candidate)

    series: list[dict[str, Any]] = []
    for symbol in sorted(candidates_by_asset):
        ordered = sorted(
            candidates_by_asset[symbol],
            key=lambda candidate: candidate["liquidity_usd"] or 0,
            reverse=True,
        )
        for candidate in ordered:
            fetched = _serialize_pool_ohlcv_candidate(candidate, client)
            if fetched is not None:
                series.append(fetched)
                print(
                    f"{symbol}: accepted {len(fetched['observations'])} hourly observations "
                    f"from {fetched['pool_address']}"
                )
                break
        else:
            print(f"{symbol}: no verified stable-pair pool returned 40+ days of hourly OHLCV")
    return series


def _number_or_none(value: Any) -> float | None:
    return _finite_number(value)


def _read_live_stress_capture(
    registry: dict[str, Any],
    vault_registry: dict[str, Any],
) -> dict[str, Any] | None:
    try:
        connection = open_connection()
    except Exception as error:
        print(f"Live collector capture unavailable ({type(error).__name__}).")
        return None

    assets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    with connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                WITH ranked AS (
                    SELECT a.run_id, a.stablecoin_id, s.symbol, s.name,
                           a.captured_at, a.dex_price_usd, a.status,
                           a.peg_health_score, a.signal_scores_json,
                           a.liquidity_24h_change_pct, a.worst_pool_dominance_pct,
                           a.dex_oracle_spread_pct, a.oracle_age_sec,
                           a.top10_holder_share_pct, a.top10_holder_delta_pts,
                           ROW_NUMBER() OVER (
                               PARTITION BY s.id ORDER BY a.captured_at DESC
                           ) AS rank
                    FROM asset_snapshots a
                    JOIN stablecoins s ON s.id = a.stablecoin_id
                    WHERE s.is_active = TRUE
                      AND a.captured_at >= now() - interval '14 days'
                )
                SELECT run_id, stablecoin_id, symbol, name, captured_at,
                       dex_price_usd, status, peg_health_score,
                       signal_scores_json, liquidity_24h_change_pct,
                       worst_pool_dominance_pct, dex_oracle_spread_pct,
                       oracle_age_sec, top10_holder_share_pct,
                       top10_holder_delta_pts
                FROM ranked
                WHERE rank <= %s
                ORDER BY symbol, captured_at
                """,
                (MAX_LIVE_POINTS,),
            )
            columns = [column.name for column in cursor.description]
            for row in cursor.fetchall():
                assets[row[2]].append(dict(zip(columns, row, strict=True)))

    eligible = [
        (symbol, rows)
        for symbol, rows in assets.items()
        if len(rows) >= 3
        and any(row["status"] in {"Warning", "Critical"} for row in rows)
    ]
    if not eligible:
        return None
    symbol, snapshots = max(
        eligible,
        key=lambda item: (
            sum(row["status"] == "Critical" for row in item[1]),
            sum(row["status"] == "Warning" for row in item[1]),
            max(
                (
                    abs(float(row["dex_price_usd"]) - 1.0)
                    for row in item[1]
                    if row["dex_price_usd"] is not None
                ),
                default=0.0,
            ),
        ),
    )
    stablecoin_id = snapshots[0]["stablecoin_id"]
    start_at = snapshots[0]["captured_at"]
    end_at = snapshots[-1]["captured_at"]
    with open_connection() as connection, connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT p.id, p.pool_address, p.base_symbol, p.quote_symbol,
                   p.is_canary_pool, ps.run_id, ps.captured_at,
                   ps.dominance_pct, ps.liquidity_usd, ps.volume_24h_usd,
                   ps.price_usd
            FROM pools p
            LEFT JOIN pool_snapshots ps
              ON ps.pool_id = p.id
             AND ps.captured_at >= %s - interval '72 hours'
             AND ps.captured_at <= %s
            WHERE p.stablecoin_id = %s
            ORDER BY p.id, ps.captured_at
            """,
            (start_at, end_at, stablecoin_id),
        )
        pool_columns = [column.name for column in cursor.description]
        pool_rows = [
            dict(zip(pool_columns, row, strict=True))
            for row in cursor.fetchall()
        ]

    verified_mints = {
        asset["mint_address"]
        for asset in registry.get("assets", [])
        if asset.get("is_active") is True
        and asset.get("mint_verified") is True
        and isinstance(asset.get("mint_address"), str)
    }
    configured_pools = vault_registry.get("pools", {})
    verified_pool_addresses = {
        address
        for address, config in configured_pools.items()
        if isinstance(config, dict)
        and config.get("mint_a") in verified_mints
        and config.get("mint_b") in verified_mints
    }
    pool_rows_by_run: dict[int, list[dict[str, Any]]] = defaultdict(list)
    history_by_pool: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in pool_rows:
        pool_id = row["id"]
        captured_at = row["captured_at"]
        if captured_at is not None and row["dominance_pct"] is not None:
            history_by_pool[pool_id].append(
                {
                    "captured_at": captured_at,
                    "dominance_pct": _number_or_none(row["dominance_pct"]),
                }
            )
        if row["run_id"] is not None:
            pool_rows_by_run[row["run_id"]].append(row)

    observations: list[dict[str, Any]] = []
    for snapshot in snapshots:
        captured_at = snapshot["captured_at"]
        pool_observations = []
        prior_history: dict[int, list[dict[str, Any]]] = {}
        for row in pool_rows_by_run.get(snapshot["run_id"], []):
            configured_stable_pair = row["pool_address"] in verified_pool_addresses
            pool_observations.append(
                {
                    "pool_id": row["id"],
                    "dominance_pct": _number_or_none(row["dominance_pct"]),
                    "liquidity_usd": _number_or_none(row["liquidity_usd"]),
                    "is_canary_pool": row["is_canary_pool"] is True,
                    "stable_pair_eligible": configured_stable_pair,
                }
            )
            history = [
                item
                for item in history_by_pool.get(row["id"], [])
                if item["captured_at"] < captured_at
                and row["pool_address"] in verified_pool_addresses
            ]
            prior_history[row["id"]] = history

        observations.append(
            {
                "captured_at": captured_at,
                "close_usd": _number_or_none(snapshot["dex_price_usd"]),
                "volume_usd": None,
                "price_source": "stored_collector_asset_snapshot",
                "collector_status": snapshot["status"],
                "_score_inputs": {
                    "captured_at": captured_at,
                    "dex_price_usd": _number_or_none(snapshot["dex_price_usd"]),
                    "pool_observations": pool_observations,
                    "pool_history": prior_history,
                    "worst_pool_dominance_pct": _number_or_none(snapshot["worst_pool_dominance_pct"]),
                    "worst_pool_zscore": None,
                    "liquidity_24h_change_pct": _number_or_none(snapshot["liquidity_24h_change_pct"]),
                    "dex_oracle_spread_pct": _number_or_none(snapshot["dex_oracle_spread_pct"]),
                    "oracle_age_sec": _number_or_none(snapshot["oracle_age_sec"]),
                    "oracle_heartbeat_sec": None,
                    "top10_holder_share_pct": _number_or_none(snapshot["top10_holder_share_pct"]),
                    "top10_holder_delta_pts": _number_or_none(snapshot["top10_holder_delta_pts"]),
                },
            }
        )

    high_severity_indices = [
        index
        for index, snapshot in enumerate(snapshots)
        if snapshot["status"] in {"Warning", "Critical"}
    ]
    if high_severity_indices:
        focus_index = max(
            high_severity_indices,
            key=lambda index: (
                1 if snapshots[index]["status"] == "Critical" else 0,
                abs(float(snapshots[index]["dex_price_usd"] or 1.0) - 1.0),
            ),
        )
        lower = max(0, focus_index - MAX_LIVE_POINTS // 2)
        upper = min(len(observations), lower + MAX_LIVE_POINTS)
        observations = observations[lower:upper]
        snapshots = snapshots[lower:upper]
    return run_replay(
        replay_id=f"live-{symbol.lower()}-{snapshots[0]['captured_at'].strftime('%Y%m%dT%H%M%SZ')}",
        symbol=symbol,
        name=snapshots[0]["name"],
        source="Supabase live collector capture",
        pool_address=None,
        dex_name=None,
        observations=observations,
        scope_note=(
            "Stored collector observations were re-scored in timestamp order with the production scoring and alert rules. "
            "Pool baseline history is restricted to readings before each timestamp; unavailable raw fields remain null."
        ),
        data_scope="Stored collector capture · available source signals",
        historical_ohlcv=False,
        asset_meta=next(
            (
                {
                    "symbol": asset["symbol"],
                    "mint_authority_active": asset.get("mint_authority_active"),
                    "freeze_authority_active": asset.get("freeze_authority_active"),
                    "authority_metadata_source": "verified registry configuration",
                }
                for asset in registry.get("assets", [])
                if asset.get("symbol") == symbol
            ),
            None,
        ),
    )


def _write_replays(document: dict[str, Any]) -> None:
    serialized = json.dumps(document, indent=2, sort_keys=True, allow_nan=False) + "\n"
    for path in OUTPUT_PATHS:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = path.with_suffix(".json.tmp")
        temporary_path.write_text(serialized, encoding="utf-8")
        temporary_path.replace(path)


def build_replay_document() -> dict[str, Any]:
    load_dotenv(ROOT / ".env", override=False)
    api_key = os.getenv("COINGECKO_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("COINGECKO_API_KEY is required to fetch attributable historical OHLCV.")

    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    vault_registry = json.loads(POOL_VAULTS_PATH.read_text(encoding="utf-8"))
    asset_meta_by_symbol = {
        str(asset.get("symbol")): {
            "symbol": asset.get("symbol"),
            "mint_authority_active": asset.get("mint_authority_active"),
            "freeze_authority_active": asset.get("freeze_authority_active"),
            "authority_metadata_source": "verified registry configuration",
        }
        for asset in registry.get("assets", [])
        if isinstance(asset, dict) and isinstance(asset.get("symbol"), str)
    }
    with CoinGeckoClient(api_key) as client:
        historical_series = _fetch_historical_series(registry, vault_registry, client)

    candidate_episodes = select_historical_episodes(historical_series)
    replays = []
    for episode in candidate_episodes:
        points = episode["window_observations"]
        first_at = points[0]["captured_at"]
        last_at = points[-1]["captured_at"]
        episode_id = (
            f"cg-{episode['symbol'].lower()}-{episode['peak_at'].strftime('%Y%m%dT%H%M%SZ')}"
        )
        replays.append(
            run_replay(
                replay_id=episode_id,
                symbol=episode["symbol"],
                name=episode["name"] or episode["symbol"],
                source="CoinGecko Onchain API hourly OHLCV",
                pool_address=episode["pool_address"],
                dex_name=episode.get("dex_name"),
                observations=points,
                scope_note=(
                    "Price deviation is scored from observed hourly OHLCV closes; volume is contextual only. "
                    "Pool skew, liquidity drop, Pyth oracle, and holder signals are null because OHLCV does not contain those observations. "
                    "The required pool-skew gate therefore keeps aggregate score and status Unknown."
                ),
                data_scope="CoinGecko hourly OHLCV · price and volume only",
                historical_ohlcv=True,
                asset_meta=asset_meta_by_symbol.get(episode["symbol"]),
            )
        )
        replays[-1]["window_start"] = _iso(first_at)
        replays[-1]["window_end"] = _iso(last_at)
        replays[-1]["peak_price_deviation_pct"] = round(
            episode["peak_deviation_pct"],
            8,
        )
        replays[-1]["peak_hourly_range_pct"] = round(
            episode["peak_intrabar_range_pct"],
            8,
        )
        replays[-1]["peak_observation_at"] = _iso(episode["peak_at"])

    live_capture = _read_live_stress_capture(registry, vault_registry)
    if live_capture is not None:
        replays.append(live_capture)

    replays.sort(key=lambda replay: replay["window_start"] or "")
    return {
        "schema_version": 1,
        "generated_at": _iso(datetime.now(timezone.utc)),
        "methodology_version": METHODOLOGY_VERSION,
        "network": "solana",
        "source_credit": ATTRIBUTION,
        "no_market_value_interpolation": True,
        "replays": replays,
    }


def main() -> int:
    document = build_replay_document()
    _write_replays(document)
    print(
        f"Generated {len(document['replays'])} replay episode(s); "
        f"{sum(replay['total_alerts_fired'] for replay in document['replays'])} "
        "replayed alert eligibility event(s)."
    )
    for replay in document["replays"]:
        print(
            f"{replay['asset_symbol']} {replay['window_start']}..{replay['window_end']} "
            f"score_floor={replay['lowest_peg_health_score']} "
            f"alerts={replay['total_alerts_fired']} scope={replay['data_scope']}"
        )
    print("Wrote collector/data/replays/replays.json and web/src/data/replays.json.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
