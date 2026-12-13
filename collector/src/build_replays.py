"""Build auditable Solana event replays scored with the six-pillar v2.0 model.

Historical episodes are assembled from CoinGecko Onchain hourly OHLCV. Pillar 1
(peg stability) and Pillar 2 (exit depth from verified pool liquidity) are
computable from those inputs, so episodes return real numeric scores instead of
``Unknown``. Liquidity health, sell pressure, holder risk, and cross-pool spread
remain unavailable for historical candles and are renormalized, with an explicit
caveat. Alerts are emitted only when severity escalates to a worse tier.
"""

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
OUTPUT_PATHS = (
    ROOT / "collector" / "data" / "replays" / "replays.json",
    ROOT / "web" / "src" / "data" / "replays.json",
)
ATTRIBUTION = "Data by CoinGecko API"
MIN_HISTORY = timedelta(days=40)
MIN_HOURLY_CANDLES = 960
EPISODE_HALF_WINDOW = timedelta(hours=12)
MAX_HISTORICAL_EPISODES = 5
MAX_LIVE_POINTS = 48
HISTORICAL_SYMBOLS = ("USDe", "USDS", "PYUSD", "USD1", "USDT")
VOLATILITY_WINDOW_HOURS = 24
EXIT_DEPTH_IMPACTS = {"1": 0.01, "2": 0.02, "5": 0.05}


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
        return (
            value.replace(tzinfo=timezone.utc)
            if value.tzinfo is None
            else value.astimezone(timezone.utc)
        )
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
            or any(
                value is None or value <= 0
                for value in (open_usd, high_usd, low_usd, close_usd)
            )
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


def exit_depth_from_liquidity(liquidity_usd: Any, impact: float) -> float | None:
    liquidity = _finite_number(liquidity_usd)
    if liquidity is None or liquidity <= 0 or impact <= 0:
        return None
    return round((liquidity / 2.0) * (math.sqrt(1.0 + impact) - 1.0), 2)


def rolling_volatility_pct(
    observations: list[dict[str, Any]], window_hours: int = VOLATILITY_WINDOW_HOURS
) -> list[float | None]:
    """RMS of trailing hourly returns, as a percentage, per observation."""
    closes = [_finite_number(item.get("close_usd")) for item in observations]
    results: list[float | None] = []
    for index in range(len(closes)):
        start = max(1, index - window_hours + 1)
        returns = []
        for position in range(start, index + 1):
            previous = closes[position - 1]
            current = closes[position]
            if previous and current and previous > 0:
                returns.append(abs((current - previous) / previous) * 100)
        results.append(
            round(math.sqrt(sum(v * v for v in returns) / len(returns)), 6)
            if returns
            else None
        )
    return results


def verified_stable_pool_candidates(
    registry: dict[str, Any],
    _vault_registry: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Return registry pools whose two tokens are both verified stablecoins."""
    assets = [
        asset
        for asset in registry.get("assets", [])
        if isinstance(asset, dict)
        and asset.get("is_active") is True
        and asset.get("mint_verified") is True
        and isinstance(asset.get("mint_address"), str)
    ]
    stable_symbols = {str(asset.get("symbol", "")).upper() for asset in assets}
    candidates: list[dict[str, Any]] = []
    for asset in assets:
        for pool in asset.get("pools", []):
            if not isinstance(pool, dict):
                continue
            address = pool.get("pool_address")
            base_symbol = str(pool.get("base_symbol") or "").upper()
            quote_symbol = str(pool.get("quote_symbol") or "").upper()
            if (
                not isinstance(address, str)
                or base_symbol not in stable_symbols
                or quote_symbol not in stable_symbols
                or asset["symbol"].upper() not in {base_symbol, quote_symbol}
            ):
                continue
            liquidity = _finite_number(pool.get("liquidity_usd"))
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
                    "liquidity_usd": liquidity,
                    "exit_depth_baseline": {
                        key: exit_depth_from_liquidity(liquidity, impact)
                        for key, impact in EXIT_DEPTH_IMPACTS.items()
                    },
                }
            )
    return candidates


def has_minimum_history(observations: list[dict[str, Any]]) -> bool:
    return (
        len(observations) >= MIN_HOURLY_CANDLES
        and observations[-1]["captured_at"] - observations[0]["captured_at"]
        >= MIN_HISTORY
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
    """Choose real, non-overlapping price-displacement windows."""
    candidates: list[dict[str, Any]] = []
    for item in series:
        for observation in item["observations"]:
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
    selected_symbols: set[str] = set()
    for candidate in candidates:
        if candidate["symbol"] in selected_symbols:
            continue
        if any(
            existing["symbol"] == candidate["symbol"]
            and existing["pool_address"] == candidate["pool_address"]
            and abs((existing["peak_at"] - candidate["peak_at"]).total_seconds())
            < 24 * 3600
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
            selected_symbols.add(candidate["symbol"])
        if len(selected) >= limit:
            break
    return selected


def _iso(value: datetime | None) -> str | None:
    return (
        value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        if value
        else None
    )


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


SEVERITY_RANK = {
    "normal": 0,
    "unknown": 0,
    "watch": 1,
    "warning": 2,
    "critical": 3,
}


def _severity_rank(status: str | None) -> int:
    """Order health statuses into severity tiers for transition-only alerts."""
    return SEVERITY_RANK.get((status or "").lower(), 0)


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
    exit_depth_baseline: dict[str, float | None] | None = None,
) -> dict[str, Any]:
    """Run timestamp-ordered observations through production v2.0 scoring."""
    points: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []
    previous_score: dict[str, Any] | None = None
    latest_alert_severity: str | None = None
    last_emitted_status: str = "Normal"
    cooldown_until: datetime | None = None

    ordered = sorted(observations, key=lambda item: item["captured_at"])
    volatilities = (
        rolling_volatility_pct(ordered) if historical_ohlcv else []
    )

    for index, observation in enumerate(ordered):
        captured_at = observation["captured_at"]
        if historical_ohlcv:
            baseline = exit_depth_baseline or {}
            inputs = {
                "captured_at": captured_at,
                "dex_price_usd": observation.get("close_usd"),
                "minute_candles": [],
                "volatility_24h_pct": volatilities[index]
                if index < len(volatilities)
                else None,
                "total_stable_liquidity_usd": baseline.get("liquidity_usd"),
                "active_pool_count": 1 if baseline.get("liquidity_usd") else 0,
                "pool_count_delta_24h": 0,
                "reserve_decay_24h_pct": 0.0,
                "volume_24h_usd": observation.get("volume_usd"),
                "volume_m5_usd": None,
                "buys_m5": 0,
                "sells_m5": 0,
                "buyers_m5": 0,
                "sellers_m5": 0,
                "price_change_m5_pct": None,
                "non_exchange_top10_pct": None,
                "exchange_share_pct": None,
                "holder_churn_24h_pct": 0.0,
                "dispersion_bps": None,
                "pool_prices_within_15bps_pct": None,
            }
        else:
            inputs = dict(observation.get("_score_inputs", {}))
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
        parameters = signals.get("protocol_parameters", {})
        # Escalate relative to the last emitted alert, not the previous candle, so
        # the two-reading persistence rule can still emit one transition event.
        if should_alert and _severity_rank(status) > _severity_rank(latest_alert_severity):
            alerts.append(
                {
                    "triggered_at": _iso(captured_at),
                    "status": status,
                    "previous_status": last_emitted_status,
                    "peg_health_score": scored["peg_health_score"],
                    "trigger_reason": _alert_reason(signals),
                    "consecutive_breaches": consecutive,
                    "escalation_override": escalation,
                    "suggested_max_ltv_pct": parameters.get(
                        "suggested_max_ltv_pct"
                    ),
                    "recommended_supply_cap_usd": parameters.get(
                        "recommended_supply_cap_usd"
                    ),
                    "delivery": "simulated eligibility; no notification was sent",
                }
            )
            latest_alert_severity = status
            last_emitted_status = status
            cooldown_until = captured_at + ALERT_COOLDOWN

        points.append(
            {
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
                "protocol_parameters": parameters,
                "collector_status": observation.get("collector_status"),
            }
        )
        previous_score = {
            "captured_at": captured_at,
            "status": status,
            "peg_health_score": scored["peg_health_score"],
            "signal_scores_json": signals,
        }

    if not points:
        raise ValueError("A replay requires at least one valid observation.")
    interval_minutes = expected_interval_minutes or (
        60.0 if historical_ohlcv else 15.0
    )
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
        for price in (
            point.get("open_usd"),
            point.get("high_usd"),
            point.get("low_usd"),
            point.get("close_usd"),
        )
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
    active_signals: set[str] = set()
    unavailable_signals: set[str] = set()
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
                "Observed hourly price displacement can be consistent with thin-pool "
                "volatility or a liquidity gap. Replays score realized peg deviation "
                "and verified-pool exit depth from CoinGecko observations."
            ),
            "evidence_limit": (
                "Historical hourly candles do not contain order flow, liquidity "
                "contraction, holder concentration, or cross-pool dispersion. Those "
                "pillars stay unavailable and renormalized; exit depth uses the "
                "verified pool's recorded reserve as a constant baseline. This is an "
                "economic risk case study, not evidence of an exploit."
            ),
        }
    else:
        mechanism_lesson = {
            "title": "Recorded Institutional Pillar Capture",
            "explanation": (
                "The stored collector capture is re-scored through the six-pillar v2.0 "
                "engine in timestamp order."
            ),
            "evidence_limit": (
                "Only pillars with recorded evidence are scored; missing pillars remain "
                "unknown and renormalized, never inferred."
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
            (abs(price - 1.0) * 100 for price in prices), default=None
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
            "coverage_pct": round(min(100.0, len(points) / expected_points * 100), 2),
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
            "Alerts fire only when severity escalates to a worse tier; repeated Critical readings do not duplicate events.",
            "Missing observations and pillar values remain null; no market values are interpolated or backfilled.",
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
        "exit_depth_baseline": {
            **(candidate.get("exit_depth_baseline") or {}),
            "liquidity_usd": candidate.get("liquidity_usd"),
        },
    }


def _fetch_historical_series(
    registry: dict[str, Any],
    client: CoinGeckoClient,
) -> list[dict[str, Any]]:
    candidates = [
        candidate
        for candidate in verified_stable_pool_candidates(registry)
        if candidate["symbol"] in HISTORICAL_SYMBOLS
    ]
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
                    f"{symbol}: accepted {len(fetched['observations'])} hourly "
                    f"observations from {fetched['pool_address']}"
                )
                break
        else:
            print(f"{symbol}: no verified stable-pair pool returned 40+ days of OHLCV")
    return series


def _score_inputs_from_stored(snapshot: dict[str, Any]) -> dict[str, Any]:
    signal_json = snapshot.get("signal_scores_json") or {}
    pillars = signal_json.get("signals", {}) if isinstance(signal_json, dict) else {}
    def raw(name: str) -> dict[str, Any]:
        if not isinstance(pillars, dict):
            return {}
        value = pillars.get(name, {})
        return value.get("raw", {}) if isinstance(value, dict) else {}

    peg = raw("peg_stability")
    depth = raw("exit_depth")
    liquidity = raw("liquidity_health")
    sell = raw("sell_pressure")
    holders = raw("holder_risk")
    spread = raw("cross_pool_spread")
    return {
        "captured_at": snapshot.get("captured_at"),
        "dex_price_usd": _finite_number(snapshot.get("dex_price_usd")),
        "minute_candles": [],
        "volatility_24h_pct": _finite_number(peg.get("volatility_24h_pct")),
        "total_stable_liquidity_usd": _finite_number(
            depth.get("total_stable_liquidity_usd")
            if depth.get("total_stable_liquidity_usd") is not None
            else snapshot.get("total_liquidity_usd")
        ),
        "active_pool_count": int(depth.get("active_pool_count") or 0),
        "pool_count_delta_24h": int(liquidity.get("pool_count_delta_24h") or 0),
        "reserve_decay_24h_pct": _finite_number(
            snapshot.get("liquidity_24h_change_pct")
        ),
        "volume_24h_usd": _finite_number(liquidity.get("volume_24h_usd")),
        "volume_m5_usd": _finite_number(liquidity.get("volume_m5_usd")),
        "buys_m5": int(sell.get("buys_m5") or 0),
        "sells_m5": int(sell.get("sells_m5") or 0),
        "buyers_m5": int(sell.get("buyers_m5") or 0),
        "sellers_m5": int(sell.get("sellers_m5") or 0),
        "price_change_m5_pct": _finite_number(sell.get("price_change_m5_pct")),
        "non_exchange_top10_pct": _finite_number(
            holders.get("non_exchange_top10_pct")
        ),
        "exchange_share_pct": _finite_number(holders.get("exchange_share_pct")),
        "holder_churn_24h_pct": _finite_number(holders.get("holder_churn_24h_pct")),
        "dispersion_bps": _finite_number(spread.get("dispersion_bps")),
        "pool_prices_within_15bps_pct": _finite_number(
            spread.get("pool_prices_within_15bps_pct")
        ),
    }


def _read_live_stress_capture(registry: dict[str, Any]) -> dict[str, Any] | None:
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
                    SELECT a.stablecoin_id, s.symbol, s.name, a.captured_at,
                           a.dex_price_usd, a.status, a.peg_health_score,
                           a.signal_scores_json, a.liquidity_24h_change_pct,
                           a.top10_holder_share_pct, a.top10_holder_delta_pts,
                           ROW_NUMBER() OVER (
                               PARTITION BY s.id ORDER BY a.captured_at DESC
                           ) AS rank
                    FROM asset_snapshots a
                    JOIN stablecoins s ON s.id = a.stablecoin_id
                    WHERE s.is_active = TRUE
                      AND a.captured_at >= now() - interval '14 days'
                      AND jsonb_exists(a.signal_scores_json, 'protocol_parameters')
                )
                SELECT stablecoin_id, symbol, name, captured_at, dex_price_usd,
                       status, peg_health_score, signal_scores_json,
                       liquidity_24h_change_pct, top10_holder_share_pct,
                       top10_holder_delta_pts
                FROM ranked
                WHERE rank <= %s
                ORDER BY symbol, captured_at
                """,
                (MAX_LIVE_POINTS,),
            )
            columns = [column.name for column in cursor.description]
            for row in cursor.fetchall():
                assets[row[1]].append(dict(zip(columns, row, strict=True)))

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
    observations = [
        {
            "captured_at": snapshot["captured_at"],
            "close_usd": _finite_number(snapshot["dex_price_usd"]),
            "volume_usd": None,
            "price_source": "stored_collector_asset_snapshot",
            "collector_status": snapshot["status"],
            "_score_inputs": _score_inputs_from_stored(snapshot),
        }
        for snapshot in snapshots
    ]
    asset_meta = next(
        (
            {
                "symbol": asset["symbol"],
                "mint_authority_active": asset.get("mint_authority_active"),
                "freeze_authority_active": asset.get("freeze_authority_active"),
                "backing_type": asset.get("backing_type", "fiat"),
                "authority_metadata_source": "verified registry configuration",
            }
            for asset in registry.get("assets", [])
            if asset.get("symbol") == symbol
        ),
        None,
    )
    return run_replay(
        replay_id=(
            f"live-{symbol.lower()}-"
            f"{snapshots[0]['captured_at'].strftime('%Y%m%dT%H%M%SZ')}"
        ),
        symbol=symbol,
        name=snapshots[0]["name"],
        source="Supabase live collector capture",
        pool_address=None,
        dex_name=None,
        observations=observations,
        scope_note=(
            "Stored collector observations were re-scored in timestamp order with the "
            "production v2.0 pillar and alert rules; unavailable raw fields remain null."
        ),
        data_scope="Stored collector capture · available pillar evidence",
        historical_ohlcv=False,
        asset_meta=asset_meta,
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
        raise RuntimeError(
            "COINGECKO_API_KEY is required to fetch attributable historical OHLCV."
        )

    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    asset_meta_by_symbol = {
        str(asset.get("symbol")): {
            "symbol": asset.get("symbol"),
            "mint_authority_active": asset.get("mint_authority_active"),
            "freeze_authority_active": asset.get("freeze_authority_active"),
            "backing_type": asset.get("backing_type", "fiat"),
            "authority_metadata_source": "verified registry configuration",
        }
        for asset in registry.get("assets", [])
        if isinstance(asset, dict) and isinstance(asset.get("symbol"), str)
    }
    with CoinGeckoClient(api_key) as client:
        historical_series = _fetch_historical_series(registry, client)

    replays: list[dict[str, Any]] = []
    for episode in select_historical_episodes(historical_series):
        points = episode["window_observations"]
        first_at = points[0]["captured_at"]
        last_at = points[-1]["captured_at"]
        replay = run_replay(
            replay_id=(
                f"cg-{episode['symbol'].lower()}-"
                f"{episode['peak_at'].strftime('%Y%m%dT%H%M%SZ')}"
            ),
            symbol=episode["symbol"],
            name=episode["name"] or episode["symbol"],
            source="CoinGecko Onchain API hourly OHLCV",
            pool_address=episode["pool_address"],
            dex_name=episode.get("dex_name"),
            observations=points,
            scope_note=(
                "Peg deviation and realized volatility are scored from observed hourly "
                "OHLCV; exit depth uses the verified pool's recorded reserve as a "
                "constant baseline. Liquidity contraction and holder concentration are "
                "null because candles do not contain them, and their weights are "
                "renormalized."
            ),
            data_scope="CoinGecko hourly OHLCV · peg deviation, exit depth",
            historical_ohlcv=True,
            asset_meta=asset_meta_by_symbol.get(episode["symbol"]),
            exit_depth_baseline=episode.get("exit_depth_baseline"),
        )
        replay["window_start"] = _iso(first_at)
        replay["window_end"] = _iso(last_at)
        replay["peak_price_deviation_pct"] = round(
            episode["peak_deviation_pct"], 8
        )
        replay["peak_hourly_range_pct"] = round(
            episode["peak_intrabar_range_pct"], 8
        )
        replay["peak_observation_at"] = _iso(episode["peak_at"])
        replays.append(replay)

    live_capture = _read_live_stress_capture(registry)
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
