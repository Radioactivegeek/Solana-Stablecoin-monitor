"""Generate a seven-day, database-backed treasury brief in Markdown."""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean, median
from typing import Any

from psycopg.rows import dict_row

from db import ROOT, open_connection

ATTRIBUTION = "Data by CoinGecko API"
EXPECTED_SYMBOLS = ("USDC", "USDT", "PYUSD", "USDS", "USDG", "USDe", "USD1")
SIGNALS = (
    ("peg_stability", "Peg Stability"),
    ("exit_depth", "Exit Depth & Slippage"),
    ("liquidity_health", "Liquidity Health"),
    ("sell_pressure", "Sell Pressure"),
    ("holder_risk", "Holder Risk"),
    ("cross_pool_spread", "Cross-Pool Spread"),
)
WINDOW = timedelta(days=7)
FRESH_SECONDS = 20 * 60
DELAYED_SECONDS = 60 * 60
OUTPUT_PATH = ROOT / "collector" / "data" / "briefs" / "latest_brief.md"


def _utc(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if parsed == parsed and abs(parsed) != float("inf") else None


def _iso(value: Any) -> str | None:
    parsed = _utc(value)
    return parsed.isoformat().replace("+00:00", "Z") if parsed else None


def _label_time(value: Any) -> str:
    parsed = _utc(value)
    return parsed.strftime("%Y-%m-%d %H:%M UTC") if parsed else "unavailable"


def _age_label(seconds: float | None) -> str:
    if seconds is None:
        return "age unavailable"
    remaining = max(0, int(seconds))
    days, remaining = divmod(remaining, 86_400)
    hours, remaining = divmod(remaining, 3_600)
    minutes, secs = divmod(remaining, 60)
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def _markdown_cell(value: Any) -> str:
    if value is None:
        return "—"
    return str(value).replace("|", r"\|").replace("\r", " ").replace("\n", " ")


def _money(value: Any) -> str:
    parsed = _number(value)
    if parsed is None:
        return "—"
    sign = "-" if parsed < 0 else ""
    return f"{sign}${abs(parsed):,.2f}"


def _price(value: Any) -> str:
    parsed = _number(value)
    return f"${parsed:.6f}" if parsed is not None else "—"


def _percent(value: Any, *, digits: int = 2) -> str:
    parsed = _number(value)
    return f"{parsed:.{digits}f}%" if parsed is not None else "—"


def _signal_availability(value: Any, signal_name: str) -> bool:
    document = value
    if isinstance(document, str):
        try:
            document = json.loads(document)
        except (TypeError, json.JSONDecodeError):
            return False
    signals = document.get("signals") if isinstance(document, dict) else None
    signal = signals.get(signal_name) if isinstance(signals, dict) else None
    return isinstance(signal, dict) and signal.get("available") is True


def _protocol_guardrail_label(value: Any) -> str:
    document = value
    if isinstance(document, str):
        try:
            document = json.loads(document)
        except (TypeError, json.JSONDecodeError):
            return "Evidence unavailable"
    guidance = document.get("protocol_risk_guidance") if isinstance(document, dict) else None
    label = guidance.get("summary_label") if isinstance(guidance, dict) else None
    return label if isinstance(label, str) and label else "Evidence unavailable"


def _current_asset(
    row: dict[str, Any] | None,
    now: datetime,
    symbol: str,
) -> dict[str, Any]:
    if row is None:
        return {
            "symbol": symbol,
            "name": symbol,
            "active": False,
            "dex_price_usd": None,
            "total_liquidity_usd": None,
            "dominance_pct": None,
            "score": None,
            "status": "Unknown",
            "freshness": "Unavailable",
            "age_seconds": None,
            "captured_at": None,
            "protocol_guardrail_label": "Evidence unavailable",
        }
    captured_at = _utc(row.get("captured_at"))
    age = (now - captured_at).total_seconds() if captured_at else None
    if age is None:
        freshness = "Unavailable"
    elif age < 0:
        freshness = "Invalid future timestamp"
    elif age <= FRESH_SECONDS:
        freshness = "Fresh"
    elif age <= DELAYED_SECONDS:
        freshness = "Delayed (cron jitter)"
    else:
        freshness = "Stale"
    status = row.get("status") or "Unknown"
    score = _number(row.get("peg_health_score"))
    active = row.get("is_active") is True
    if not active or freshness in {"Unavailable", "Invalid future timestamp", "Stale"}:
        status = "Unknown"
        score = None
    return {
        "symbol": row["symbol"],
        "name": row["name"],
        "active": active,
        "dex_price_usd": _number(row.get("dex_price_usd")),
        "total_liquidity_usd": _number(row.get("total_liquidity_usd")),
        "dominance_pct": _number(row.get("worst_pool_dominance_pct")),
        "score": score,
        "status": status if status in {"Normal", "Watch", "Warning", "Critical", "Unknown"} else "Unknown",
        "freshness": freshness,
        "age_seconds": age,
        "captured_at": _iso(captured_at),
        "protocol_guardrail_label": _protocol_guardrail_label(
            row.get("signal_scores_json")
        ),
    }


def fetch_brief_data(
    connection: Any,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Read bounded seven-day observations and the latest snapshot per tracked asset."""
    now = _utc(now or datetime.now(timezone.utc))
    if now is None:
        raise ValueError("Brief generation time must be a valid UTC timestamp.")
    window_start = now - WINDOW

    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            SELECT s.symbol, s.name, s.is_active,
                   snap.dex_price_usd, snap.total_liquidity_usd,
                   snap.worst_pool_dominance_pct, snap.peg_health_score,
                   snap.status, snap.captured_at, snap.signal_scores_json
            FROM stablecoins s
            LEFT JOIN LATERAL (
                SELECT dex_price_usd, total_liquidity_usd,
                       worst_pool_dominance_pct, peg_health_score,
                       status, captured_at, signal_scores_json
                FROM asset_snapshots
                WHERE stablecoin_id = s.id AND captured_at <= %s
                  AND jsonb_exists(signal_scores_json, 'protocol_parameters')
                ORDER BY captured_at DESC
                LIMIT 1
            ) snap ON TRUE
            WHERE s.symbol = ANY(%s)
            """,
            (now, list(EXPECTED_SYMBOLS)),
        )
        current_rows = cursor.fetchall()

        cursor.execute(
            """
            SELECT s.symbol, a.captured_at, a.dex_price_usd,
                   a.total_liquidity_usd, a.worst_pool_dominance_pct,
                   a.signal_scores_json
            FROM asset_snapshots a
            JOIN stablecoins s ON s.id = a.stablecoin_id
            WHERE s.symbol = ANY(%s)
              AND a.captured_at >= %s
              AND a.captured_at <= %s
              AND jsonb_exists(a.signal_scores_json, 'protocol_parameters')
            ORDER BY s.symbol, a.captured_at
            """,
            (list(EXPECTED_SYMBOLS), window_start, now),
        )
        snapshots = cursor.fetchall()

        cursor.execute(
            """
            SELECT started_at, completed_at, status, assets_processed
            FROM collector_runs
            WHERE started_at >= %s AND started_at <= %s
            ORDER BY started_at
            """,
            (window_start, now),
        )
        runs = cursor.fetchall()

        cursor.execute(
            """
            SELECT s.symbol, a.triggered_at, a.severity, a.previous_status,
                   a.new_status, a.peg_health_score, a.trigger_reason
            FROM alerts a
            JOIN stablecoins s ON s.id = a.stablecoin_id
            WHERE a.triggered_at >= %s
              AND a.triggered_at <= %s
              AND s.symbol = ANY(%s)
            ORDER BY a.triggered_at DESC
            LIMIT 25
            """,
            (window_start, now, list(EXPECTED_SYMBOLS)),
        )
        alerts = cursor.fetchall()
        cursor.execute(
            """
            SELECT count(*) AS alert_count
            FROM alerts a
            JOIN stablecoins s ON s.id = a.stablecoin_id
            WHERE a.triggered_at >= %s
              AND a.triggered_at <= %s
              AND s.symbol = ANY(%s)
            """,
            (window_start, now, list(EXPECTED_SYMBOLS)),
        )
        alert_count = int(cursor.fetchone()["alert_count"])

    current_by_symbol = {row["symbol"]: row for row in current_rows}
    assets = [
        _current_asset(current_by_symbol.get(symbol), now, symbol)
        for symbol in EXPECTED_SYMBOLS
    ]

    signal_coverage: dict[str, dict[str, int]] = {}
    for signal, _label in SIGNALS:
        available = sum(
            _signal_availability(row.get("signal_scores_json"), signal)
            for row in snapshots
        )
        signal_coverage[signal] = {
            "available": available,
            "observed": len(snapshots),
        }

    observed_times = [
        parsed
        for parsed in (
            _utc(row.get("captured_at")) for row in snapshots
        )
        if parsed is not None
    ]
    run_times = [
        parsed
        for parsed in (_utc(row.get("started_at")) for row in runs)
        if parsed is not None
    ]
    observed_window_start = min(observed_times + run_times) if observed_times or run_times else window_start
    sorted_run_times = sorted(run_times)
    intervals_minutes = [
        (right - left).total_seconds() / 60
        for left, right in zip(sorted_run_times, sorted_run_times[1:])
        if right > left
    ]
    status_counts = Counter(str(row.get("status") or "unknown") for row in runs)
    normalized_snapshots = [
        {
            **row,
            "captured_at": _iso(row.get("captured_at")),
            "dex_price_usd": _number(row.get("dex_price_usd")),
            "total_liquidity_usd": _number(row.get("total_liquidity_usd")),
            "worst_pool_dominance_pct": _number(row.get("worst_pool_dominance_pct")),
        }
        for row in snapshots
    ]
    normalized_alerts = [
        {
            **row,
            "triggered_at": _iso(row.get("triggered_at")),
            "peg_health_score": _number(row.get("peg_health_score")),
        }
        for row in alerts
    ]

    return {
        "generated_at": _iso(now),
        "window_start": _iso(observed_window_start),
        "window_end": _iso(now),
        "requested_window_start": _iso(window_start),
        "snapshot_count": len(snapshots),
        "assets": assets,
        "snapshots": normalized_snapshots,
        "runs": [
            {
                **row,
                "started_at": _iso(row.get("started_at")),
                "completed_at": _iso(row.get("completed_at")),
            }
            for row in runs
        ],
        "run_count": len(runs),
        "run_status_counts": dict(status_counts),
        "average_cadence_minutes": mean(intervals_minutes) if intervals_minutes else None,
        "median_cadence_minutes": median(intervals_minutes) if intervals_minutes else None,
        "alerts": normalized_alerts,
        "alert_count": alert_count,
        "signal_coverage": signal_coverage,
    }


def _change_rows(data: dict[str, Any], field: str) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in data.get("snapshots", []):
        if _number(row.get(field)) is not None:
            grouped[str(row.get("symbol", ""))].append(row)
    results = []
    for symbol, rows in grouped.items():
        if len(rows) < 2:
            continue
        start = _number(rows[0].get(field))
        end = _number(rows[-1].get(field))
        if start is None or end is None:
            continue
        results.append(
            {
                "symbol": symbol,
                "start": start,
                "end": end,
                "delta": end - start,
            }
        )
    return sorted(results, key=lambda row: abs(row["delta"]), reverse=True)


def build_weekly_brief(data: dict[str, Any]) -> str:
    """Render a safe, deterministic Markdown report from normalized observations."""
    assets = data.get("assets", [])
    statuses = Counter(asset.get("status", "Unknown") for asset in assets)
    generated_at = data.get("generated_at")
    start_label = _label_time(data.get("window_start"))
    end_label = _label_time(data.get("window_end"))
    observed_window_days = None
    start_dt, end_dt = _utc(data.get("window_start")), _utc(data.get("window_end"))
    if start_dt and end_dt:
        observed_window_days = max(0, (end_dt - start_dt).total_seconds() / 86_400)

    lines = [
        "# Weekly Solana Stablecoin Protocol Risk Brief",
        "",
        "For stablecoin issuers, lending and borrowing protocols, vault curators, and depeg risk analysts.",
        "",
        f"**Generated:** {_label_time(generated_at)}",
        "",
        f"**Available collection window:** {start_label} — {end_label}"
        + (
            f" ({observed_window_days:.1f} days of recorded collection)"
            if observed_window_days is not None
            else ""
        ),
        "",
        "## Executive Summary & Current Status",
        "",
        (
            f"Current observed status across {len(assets)} tracked assets: "
            + ", ".join(
                f"{status} {statuses.get(status, 0)}"
                for status in ("Critical", "Warning", "Watch", "Unknown", "Normal")
            )
            + f". The report includes {data.get('snapshot_count', 0)} stored asset snapshots "
            f"and {data.get('run_count', 0)} collector runs in the trailing seven-day query window."
        ),
        "",
        "| Symbol | DEX Price | vs. $1.00 | Tracked Liquidity | Stable-Pair Dominance | Peg-Health Score | Status | Freshness |",
        "|:--|--:|--:|--:|--:|--:|:--|:--|",
    ]
    for asset in assets:
        price = _number(asset.get("dex_price_usd"))
        deviation_bps = (price - 1.0) * 10_000 if price is not None else None
        score = _number(asset.get("score"))
        age = asset.get("age_seconds")
        freshness = str(asset.get("freshness", "Unavailable"))
        if age is not None:
            freshness += f" · {_age_label(_number(age))}"
        if not asset.get("active"):
            freshness = "Not active in registry"
        lines.append(
            "| "
            + " | ".join(
                _markdown_cell(value)
                for value in (
                    asset.get("symbol"),
                    _price(price),
                    f"{deviation_bps:+.2f} bps" if deviation_bps is not None else "—",
                    _money(asset.get("total_liquidity_usd")),
                    _percent(asset.get("dominance_pct")),
                    f"{score:.1f}/100" if score is not None else "—",
                    asset.get("status", "Unknown"),
                    freshness,
                )
            )
            + " |"
        )

    lines.extend(
        [
            "",
            "A stale, missing, inactive, or invalid-timestamp snapshot is shown as `Unknown` with no score. Delayed observations retain their recorded score/status but are not new market quotes.",
            "",
            "## Protocol & Issuer Guardrail Review",
            "",
            "Economic-pattern labels are decision-support only; they are not smart-contract audits, exploit findings, or guarantees of loss prevention.",
            "",
        ]
    )
    for asset in assets:
        lines.append(
            f"- **{_markdown_cell(asset.get('symbol'))} · {_markdown_cell(asset.get('status', 'Unknown'))}:** "
            f"{_markdown_cell(asset.get('protocol_guardrail_label', 'Evidence unavailable'))}."
        )
    lines.extend(
        [
            "",
            "## Notable Changes & Stress Events",
            "",
            f"Changes compare the first and last available non-null observations within the requested trailing seven-day window ({_label_time(data.get('requested_window_start'))} onward). Missing endpoints are omitted, not filled.",
            "",
        ]
    )
    price_changes = _change_rows(data, "dex_price_usd")[:3]
    liquidity_changes = _change_rows(data, "total_liquidity_usd")[:3]
    dominance_changes = _change_rows(data, "worst_pool_dominance_pct")[:3]
    lines.append("### Largest DEX price shifts")
    if price_changes:
        lines.extend(
            f"- **{_markdown_cell(row['symbol'])}:** {_price(row['start'])} → {_price(row['end'])} "
            f"({row['delta'] * 10_000:+.2f} bps)."
            for row in price_changes
        )
    else:
        lines.append("- Insufficient comparable non-null observations to calculate a price shift.")
    lines.extend(["", "### Largest tracked-liquidity shifts"])
    if liquidity_changes:
        for row in liquidity_changes:
            pct = row["delta"] / abs(row["start"]) * 100 if row["start"] else None
            lines.append(
                f"- **{_markdown_cell(row['symbol'])}:** {_money(row['start'])} → "
                f"{_money(row['end'])} ({_money(row['delta'])}; "
                f"{_percent(pct, digits=1)})."
            )
    else:
        lines.append("- Insufficient comparable non-null observations to calculate a liquidity shift.")
    lines.extend(["", "### Largest stable-pair dominance shifts"])
    if dominance_changes:
        lines.extend(
            f"- **{_markdown_cell(row['symbol'])}:** {_percent(row['start'])} → "
            f"{_percent(row['end'])} ({row['delta']:+.2f} percentage points)."
            for row in dominance_changes
        )
    else:
        lines.append("- Insufficient comparable stable-pair observations to calculate a dominance shift.")

    alert_count = int(data.get("alert_count", len(data.get("alerts", []))))
    lines.extend(["", f"### Triggered alerts ({alert_count} total in window)"])
    alerts = data.get("alerts", [])
    if alerts:
        for alert in alerts:
            score = _number(alert.get("peg_health_score"))
            transition = alert.get("previous_status") or "—"
            reason = _markdown_cell(alert.get("trigger_reason") or "Reason unavailable")
            lines.append(
                f"- {_label_time(alert.get('triggered_at'))} — **{_markdown_cell(alert.get('symbol'))} "
                f"{_markdown_cell(alert.get('severity'))}** ({_markdown_cell(transition)} → "
                f"{_markdown_cell(alert.get('new_status'))}; score "
                f"{f'{score:.1f}/100' if score is not None else 'Unknown'}): {reason}."
            )
        if alert_count > len(alerts):
            lines.append(f"- Showing the latest {len(alerts)} of {alert_count} stored alerts.")
    else:
        lines.append("- No alerts were recorded in this window.")

    run_count = int(data.get("run_count", len(data.get("runs", []))))
    run_status = data.get("run_status_counts", {})
    avg_cadence = _number(data.get("average_cadence_minutes"))
    median_cadence = _number(data.get("median_cadence_minutes"))
    lines.extend(
        [
            "",
            "## Collector Uptime & Data Coverage",
            "",
            f"- **Observed runs:** {run_count} ({int(run_status.get('succeeded', 0))} succeeded, "
            f"{int(run_status.get('partial', 0))} partial, {int(run_status.get('failed', 0))} failed, "
            f"{int(run_status.get('running', 0))} still marked running).",
            "- **Observed polling cadence:** "
            + (
                f"mean {avg_cadence:.1f} minutes; median {median_cadence:.1f} minutes, "
                "calculated from differences between actual `started_at` timestamps."
                if avg_cadence is not None and median_cadence is not None
                else "not enough recorded run timestamps to calculate."
            ),
            "",
            "| Signal | Available observations | Unavailable observations |",
            "|:--|--:|--:|",
        ]
    )
    signal_coverage = data.get("signal_coverage", {})
    for signal, label in SIGNALS:
        coverage = signal_coverage.get(signal, {})
        observed = int(coverage.get("observed", data.get("snapshot_count", 0)))
        available = int(coverage.get("available", 0))
        unavailable = max(0, observed - available)
        lines.append(f"| {label} | {available}/{observed} | {unavailable}/{observed} |")
    lines.extend(
        [
            "",
            "Signal availability is counted from stored `signal_scores_json` records; missing fields count as unavailable, never as zero or healthy. The six pillars are Peg Stability (25%), Exit Depth & Slippage Curve (25%), Liquidity Health (20%), Sell Pressure (15%), Holder Risk (10%), and Cross-Pool Spread (5%).",
            "Historical and OHLCV-only captures do not contain 24h liquidity contraction or holder concentration; those pillars remain unavailable and their weights are renormalized rather than inferred.",
            "",
            "## Methodology & Disclaimer",
            "",
            "The version 2.0 score is a Gauntlet/Chaos Labs-aligned 0–100 health indicator. Peg Stability is required; missing optional-pillar weights are renormalized, and missing or stale price evidence yields `Unknown` with a null score. Each asset also carries deterministic protocol parameters by risk band: 90/95 Normal, 80/90 Watch, 60/80 Warning, 30/60 Critical max LTV and liquidation threshold, with a supply cap sized to 10x, 5x, or 2x the 2% exit depth. Watch is shown in dashboard and brief status but does not trigger push alerts; Warning/Critical alerts require two consecutive readings and use recovery hysteresis. A 60-minute cooldown is checked against the asset's latest alert, with Warning-to-Critical escalation bypass.",
            "",
            "Read the full [methodology](/methodology). Guardrails describe potential economic/logic failure patterns for protocol risk review; they are not smart-contract audits or exploit detection. This monitor flags stress within the polling interval, is not insurance, and cannot move funds. Changes are calculated from stored observations; they are not forecasts or executable liquidity quotes.",
            "",
            f"**{ATTRIBUTION}**",
            "",
        ]
    )
    return "\n".join(lines)


def generate_weekly_brief() -> Path:
    now = datetime.now(timezone.utc)
    with open_connection() as connection:
        data = fetch_brief_data(connection, now=now)
    markdown = build_weekly_brief(data)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(markdown, encoding="utf-8")
    return OUTPUT_PATH


def main() -> int:
    try:
        output = generate_weekly_brief()
    except Exception as exc:
        print(
            f"Weekly brief generation failed ({type(exc).__name__}). "
            "Verify DATABASE_URL_SESSION, SSL connectivity, and the Supabase schema.",
            file=sys.stderr,
        )
        return 1
    print(f"Generated weekly brief: {output.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
