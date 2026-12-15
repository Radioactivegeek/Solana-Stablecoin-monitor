import "server-only";

import { getDb } from "@/lib/db";
import {
  FUTURE_TIMESTAMP_TOLERANCE_SEC,
  getSnapshotFreshness,
} from "@/lib/freshness";

const ATTRIBUTION = "Data by CoinGecko API";
const SYMBOLS = ["USDC", "USDT", "PYUSD", "USDS", "USDG", "USDe", "USD1"];
const SIGNALS = [
  ["peg_stability", "Peg Stability"],
  ["exit_depth", "Exit Depth & Slippage"],
  ["liquidity_health", "Liquidity Health"],
  ["sell_pressure", "Sell Pressure"],
  ["holder_risk", "Holder Risk"],
  ["cross_pool_spread", "Cross-Pool Spread"],
] as const;
const WINDOW_MS = 7 * 24 * 60 * 60 * 1000;

type DbNumber = number | string | null;
type DbTime = Date | string | null;
type JsonRecord = Record<string, unknown>;
type HealthStatus = "Normal" | "Watch" | "Warning" | "Critical" | "Unknown";

interface AssetRow {
  symbol: string;
  name: string;
  is_active: boolean;
  dex_price_usd: DbNumber;
  total_liquidity_usd: DbNumber;
  worst_pool_dominance_pct: DbNumber;
  peg_health_score: DbNumber;
  status: string | null;
  captured_at: DbTime;
  signal_scores_json: JsonRecord | string | null;
}

interface SnapshotRow {
  symbol: string;
  captured_at: DbTime;
  dex_price_usd: DbNumber;
  total_liquidity_usd: DbNumber;
  worst_pool_dominance_pct: DbNumber;
  signal_scores_json: JsonRecord | string | null;
}

interface RunRow {
  started_at: DbTime;
  completed_at: DbTime;
  status: string;
  assets_processed: number;
}

interface AlertRow {
  symbol: string;
  triggered_at: DbTime;
  severity: string;
  previous_status: string | null;
  new_status: string;
  peg_health_score: DbNumber;
  trigger_reason: string;
}

export interface BriefAsset {
  symbol: string;
  name: string;
  registered: boolean;
  active: boolean;
  dex_price_usd: number | null;
  deviation_bps: number | null;
  total_liquidity_usd: number | null;
  dominance_pct: number | null;
  score: number | null;
  status: HealthStatus;
  freshness: "fresh" | "delayed" | "stale" | "unavailable";
  freshness_label: string;
  age_seconds: number | null;
  captured_at: string | null;
  protocol_guardrail_label: string;
  guardrail_action: string;
  recommended_supply_cap_usd: number | null;
  suggested_max_ltv_pct: number | null;
  suggested_liquidation_threshold_pct: number | null;
}

export interface BriefChange {
  symbol: string;
  start: number;
  end: number;
  delta: number;
}

export interface BriefAlert {
  symbol: string;
  triggered_at: string | null;
  severity: string;
  previous_status: string | null;
  new_status: string;
  peg_health_score: number | null;
  trigger_reason: string;
}

export interface WeeklyBrief {
  generated_at: string;
  window_start: string;
  window_end: string;
  requested_window_start: string;
  snapshot_count: number;
  assets: BriefAsset[];
  price_changes: BriefChange[];
  liquidity_changes: BriefChange[];
  dominance_changes: BriefChange[];
  run_count: number;
  run_status_counts: Record<string, number>;
  average_cadence_minutes: number | null;
  median_cadence_minutes: number | null;
  signal_coverage: Array<{
    key: string;
    label: string;
    available: number;
    observed: number;
  }>;
  alerts: BriefAlert[];
  alert_count: number;
  attribution: string;
  markdown: string;
}

function number(value: DbNumber): number | null {
  if (value === null) return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function date(value: DbTime): Date | null {
  if (value === null) return null;
  const parsed = value instanceof Date ? value : new Date(value);
  return Number.isNaN(parsed.valueOf()) ? null : parsed;
}

function iso(value: DbTime): string | null {
  return date(value)?.toISOString() ?? null;
}

function timeLabel(value: string | null): string {
  if (!value) return "unavailable";
  return `${new Date(value).toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

function ageLabel(seconds: number | null): string {
  if (seconds === null) return "age unavailable";
  const remaining = Math.max(0, Math.floor(seconds));
  const days = Math.floor(remaining / 86_400);
  const hours = Math.floor((remaining % 86_400) / 3_600);
  const minutes = Math.floor((remaining % 3_600) / 60);
  const secs = remaining % 60;
  if (days) return `${days}d ${hours}h`;
  if (hours) return `${hours}h ${minutes}m`;
  if (minutes) return `${minutes}m ${secs}s`;
  return `${secs}s`;
}

function markdownCell(value: unknown): string {
  if (value === null || value === undefined) return "—";
  return String(value).replaceAll("|", "\\|").replaceAll("\r", " ").replaceAll("\n", " ");
}

function price(value: number | null): string {
  return value === null ? "—" : `$${value.toFixed(6)}`;
}

function money(value: number | null): string {
  return value === null
    ? "—"
    : `$${value.toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ",")}`;
}

function percent(value: number | null, digits = 2): string {
  return value === null ? "—" : `${value.toFixed(digits)}%`;
}

function signalAvailable(value: SnapshotRow["signal_scores_json"], key: string): boolean {
  let document: unknown = value;
  if (typeof document === "string") {
    try {
      document = JSON.parse(document) as unknown;
    } catch {
      return false;
    }
  }
  if (!document || typeof document !== "object") return false;
  const signals = (document as JsonRecord).signals;
  if (!signals || typeof signals !== "object") return false;
  const signal = (signals as JsonRecord)[key];
  return Boolean(signal && typeof signal === "object" && (signal as JsonRecord).available === true);
}

function protocolGuardrailLabel(value: AssetRow["signal_scores_json"]): string {
  let document: unknown = value;
  if (typeof document === "string") {
    try {
      document = JSON.parse(document) as unknown;
    } catch {
      return "Evidence unavailable";
    }
  }
  if (!document || typeof document !== "object") return "Evidence unavailable";
  const guidance = (document as JsonRecord).protocol_risk_guidance;
  if (!guidance || typeof guidance !== "object") return "Evidence unavailable";
  const label = (guidance as JsonRecord).summary_label;
  return typeof label === "string" && label ? label : "Evidence unavailable";
}

function protocolParameters(value: AssetRow["signal_scores_json"]): JsonRecord {
  let document: unknown = value;
  if (typeof document === "string") {
    try {
      document = JSON.parse(document) as unknown;
    } catch {
      return {};
    }
  }
  if (!document || typeof document !== "object") return {};
  const parameters = (document as JsonRecord).protocol_parameters;
  return parameters && typeof parameters === "object"
    ? (parameters as JsonRecord)
    : {};
}

function healthStatus(value: string | null): HealthStatus {
  return value === "Normal" || value === "Watch" || value === "Warning"
    || value === "Critical" || value === "Unknown"
    ? value
    : "Unknown";
}

function changeRows(rows: SnapshotRow[], field: keyof Pick<
  SnapshotRow,
  "dex_price_usd" | "total_liquidity_usd" | "worst_pool_dominance_pct"
>): BriefChange[] {
  const grouped = new Map<string, Array<{ time: number; value: number }>>();
  for (const row of rows) {
    const observed = number(row[field]);
    const timestamp = date(row.captured_at)?.valueOf();
    if (observed === null || timestamp === undefined) continue;
    const history = grouped.get(row.symbol) ?? [];
    history.push({ time: timestamp, value: observed });
    grouped.set(row.symbol, history);
  }
  return [...grouped.entries()]
    .flatMap(([symbol, history]) => {
      history.sort((left, right) => left.time - right.time);
      if (history.length < 2) return [];
      const start = history[0].value;
      const end = history[history.length - 1].value;
      return [{ symbol, start, end, delta: end - start }];
    })
    .sort((left, right) => Math.abs(right.delta) - Math.abs(left.delta))
    .slice(0, 3);
}

function renderMarkdown(brief: Omit<WeeklyBrief, "markdown">): string {
  const statuses = new Map<string, number>();
  for (const asset of brief.assets) {
    statuses.set(asset.status, (statuses.get(asset.status) ?? 0) + 1);
  }
  const lines = [
    "# Stablescene — Weekly Stablecoin Risk Brief",
    "",
    `**Generated:** ${timeLabel(brief.generated_at)}`,
    "",
    `**Available collection window:** ${timeLabel(brief.window_start)} — ${timeLabel(brief.window_end)}`,
    "",
    "## Executive Summary & Current Status",
    "",
    `Current observed status across ${brief.assets.length} tracked assets: ${
      ["Critical", "Warning", "Watch", "Unknown", "Normal"]
        .map((status) => `${status} ${statuses.get(status) ?? 0}`)
        .join(", ")
    }. The report includes ${brief.snapshot_count} stored asset snapshots and ${brief.run_count} collector runs in the trailing seven-day query window.`,
    "",
    "| Symbol | DEX Price | vs. $1.00 | Tracked Liquidity | Stable-Pair Dominance | Peg-Health Score | Status | Freshness |",
    "|:--|--:|--:|--:|--:|--:|:--|:--|",
  ];
  for (const asset of brief.assets) {
    const score = asset.score === null ? "—" : `${asset.score.toFixed(1)}/100`;
    const freshness = asset.active
      ? `${asset.freshness_label} · ${ageLabel(asset.age_seconds)}`
    : asset.registered
      ? "Not active in registry"
      : "Registry row missing";
    lines.push(
      `| ${[
        asset.symbol,
        price(asset.dex_price_usd),
        asset.deviation_bps === null ? "—" : `${asset.deviation_bps >= 0 ? "+" : ""}${asset.deviation_bps.toFixed(2)} bps`,
        money(asset.total_liquidity_usd),
        percent(asset.dominance_pct),
        score,
        asset.status,
        freshness,
      ].map(markdownCell).join(" | ")} |`,
    );
  }
  lines.push(
    "",
    "A stale, missing, inactive, or invalid-timestamp snapshot is shown as `Unknown` with no score. Delayed observations retain their recorded score/status but are not new market quotes.",
    "",
    "## Protocol & Issuer Guardrail Review",
    "",
    "Economic-pattern labels are decision-support only; they are not smart-contract audits, exploit findings, or guarantees of loss prevention.",
    "",
    ...brief.assets.map((asset) =>
      `- **${markdownCell(asset.symbol)} · ${markdownCell(asset.status)}:** ${markdownCell(asset.protocol_guardrail_label)}.`,
    ),
    "",
    "## Suggested Protocol Parameters",
    "",
    "Deterministic Gauntlet/Chaos Labs-aligned guardrails. Supply cap scales 10× / 5× / 2× the 2% exit depth by band and is frozen at $0 during Critical.",
    "",
    "| Symbol | Status | Suggested Max LTV | Liquidation Threshold | Recommended Supply Cap | Guardrail |",
    "|:--|:--|--:|--:|--:|:--|",
    ...brief.assets.map((asset) =>
      `| ${[
        asset.symbol,
        asset.status,
        asset.suggested_max_ltv_pct === null ? "Pause" : `${asset.suggested_max_ltv_pct}%`,
        asset.suggested_liquidation_threshold_pct === null
          ? "—"
          : `${asset.suggested_liquidation_threshold_pct}%`,
        money(asset.recommended_supply_cap_usd),
        asset.guardrail_action,
      ].map(markdownCell).join(" | ")} |`,
    ),
    "",
    "## Notable Changes & Stress Events",
    "",
    `Changes compare the first and last available non-null observations within the requested trailing seven-day window (${timeLabel(brief.requested_window_start)} onward). Missing endpoints are omitted, not filled.`,
    "",
    "### Largest DEX price shifts",
  );
  if (brief.price_changes.length) {
    for (const row of brief.price_changes) {
      lines.push(`- **${markdownCell(row.symbol)}:** ${price(row.start)} → ${price(row.end)} (${row.delta * 10_000 >= 0 ? "+" : ""}${(row.delta * 10_000).toFixed(2)} bps).`);
    }
  } else {
    lines.push("- Insufficient comparable non-null observations to calculate a price shift.");
  }
  lines.push("", "### Largest tracked-liquidity shifts");
  if (brief.liquidity_changes.length) {
    for (const row of brief.liquidity_changes) {
      const pct = row.start ? row.delta / Math.abs(row.start) * 100 : null;
      lines.push(`- **${markdownCell(row.symbol)}:** ${money(row.start)} → ${money(row.end)} (${money(row.delta)}; ${percent(pct, 1)}).`);
    }
  } else {
    lines.push("- Insufficient comparable non-null observations to calculate a liquidity shift.");
  }
  lines.push("", `### Triggered alerts (${brief.alert_count} total in window)`);
  if (brief.alerts.length) {
    for (const alert of brief.alerts) {
      const score = alert.peg_health_score === null ? "Unknown" : `${alert.peg_health_score.toFixed(1)}/100`;
      lines.push(`- ${timeLabel(alert.triggered_at)} — **${markdownCell(alert.symbol)} ${markdownCell(alert.severity)}** (${markdownCell(alert.previous_status ?? "—")} → ${markdownCell(alert.new_status)}; score ${score}): ${markdownCell(alert.trigger_reason)}.`);
    }
    if (brief.alert_count > brief.alerts.length) {
      lines.push(`- Showing the latest ${brief.alerts.length} of ${brief.alert_count} stored alerts.`);
    }
  } else {
    lines.push("- No alerts were recorded in this window.");
  }
  const statusCounts = brief.run_status_counts;
  const cadence = brief.average_cadence_minutes === null || brief.median_cadence_minutes === null
    ? "not enough recorded run timestamps to calculate."
    : `mean ${brief.average_cadence_minutes.toFixed(1)} minutes; median ${brief.median_cadence_minutes.toFixed(1)} minutes, calculated from differences between actual \`started_at\` timestamps.`;
  lines.push(
    "",
    "## Collector Uptime & Data Coverage",
    "",
    `- **Observed runs:** ${brief.run_count} (${statusCounts.succeeded ?? 0} succeeded, ${statusCounts.partial ?? 0} partial, ${statusCounts.failed ?? 0} failed, ${statusCounts.running ?? 0} still marked running).`,
    `- **Observed polling cadence:** ${cadence}`,
    "",
    "| Signal | Available observations | Unavailable observations |",
    "|:--|--:|--:|",
  );
  for (const signal of brief.signal_coverage) {
    lines.push(`| ${signal.label} | ${signal.available}/${signal.observed} | ${Math.max(0, signal.observed - signal.available)}/${signal.observed} |`);
  }
  lines.push(
    "",
    "Signal availability is counted from stored `signal_scores_json` records; missing fields count as unavailable, never as zero or healthy. The six pillars are Peg Stability (25%), Exit Depth & Slippage Curve (25%), Liquidity Health (20%), Sell Pressure (15%), Holder Risk (10%), and Cross-Pool Spread (5%).",
    "Historical and OHLCV-only captures do not contain liquidity contraction or holder concentration; those pillars are renormalized rather than inferred.",
    "",
    "## Methodology & Disclaimer",
    "",
    "The version 2.0 score is a Gauntlet/Chaos Labs-aligned 0–100 health indicator. Peg Stability is required; missing optional-pillar weights are renormalized, and missing or stale price evidence yields `Unknown` with a null score. Watch is shown in dashboard and brief status but does not trigger push alerts; Warning/Critical alerts require two consecutive readings and use recovery hysteresis. A 60-minute cooldown is checked against the asset's latest alert, with Warning-to-Critical escalation bypass.",
    "",
    "Read the full [methodology](/methodology). Guardrails describe potential economic/logic failure patterns for protocol risk review; they are not smart-contract audits or exploit findings. This monitor flags stress within the polling interval, is not insurance, and cannot move funds. Changes are calculated from stored observations; they are not forecasts or executable liquidity quotes.",
    "",
    `**${ATTRIBUTION}**`,
    "",
  );
  return lines.join("\n");
}

export async function getWeeklyBrief(): Promise<WeeklyBrief> {
  const db = getDb();
  const now = new Date();
  const requestedStart = new Date(now.valueOf() - WINDOW_MS);
  const assetRows = await db<AssetRow[]>`
    SELECT s.symbol, s.name, s.is_active,
      snap.dex_price_usd, snap.total_liquidity_usd,
      snap.worst_pool_dominance_pct, snap.peg_health_score,
      snap.status, snap.captured_at, snap.signal_scores_json
    FROM stablecoins s
    LEFT JOIN LATERAL (
      SELECT dex_price_usd, total_liquidity_usd,
        worst_pool_dominance_pct, peg_health_score, status, captured_at,
        signal_scores_json
      FROM asset_snapshots
      WHERE stablecoin_id = s.id AND captured_at <= ${now}
        AND jsonb_exists(signal_scores_json, 'protocol_parameters')
      ORDER BY captured_at DESC
      LIMIT 1
    ) snap ON TRUE
    WHERE s.symbol = ANY(${SYMBOLS}::text[])
  `;
  const snapshots = await db<SnapshotRow[]>`
    SELECT s.symbol, a.captured_at, a.dex_price_usd,
      a.total_liquidity_usd, a.worst_pool_dominance_pct,
      a.signal_scores_json
    FROM asset_snapshots a
    JOIN stablecoins s ON s.id = a.stablecoin_id
    WHERE s.symbol = ANY(${SYMBOLS}::text[])
      AND a.captured_at >= ${requestedStart}
      AND a.captured_at <= ${now}
      AND jsonb_exists(a.signal_scores_json, 'protocol_parameters')
    ORDER BY s.symbol, a.captured_at
  `;
  const runs = await db<RunRow[]>`
    SELECT started_at, completed_at, status, assets_processed
    FROM collector_runs
    WHERE started_at >= ${requestedStart} AND started_at <= ${now}
    ORDER BY started_at
  `;
  const alerts = await db<AlertRow[]>`
    SELECT s.symbol, a.triggered_at, a.severity, a.previous_status,
      a.new_status, a.peg_health_score, a.trigger_reason
    FROM alerts a
    JOIN stablecoins s ON s.id = a.stablecoin_id
    WHERE a.triggered_at >= ${requestedStart}
      AND a.triggered_at <= ${now}
      AND s.symbol = ANY(${SYMBOLS}::text[])
    ORDER BY a.triggered_at DESC
    LIMIT 25
  `;
  const countRows = await db<Array<{ alert_count: number | string }>>`
    SELECT count(*) AS alert_count
    FROM alerts a
    JOIN stablecoins s ON s.id = a.stablecoin_id
    WHERE a.triggered_at >= ${requestedStart}
      AND a.triggered_at <= ${now}
      AND s.symbol = ANY(${SYMBOLS}::text[])
  `;
  const currentBySymbol = new Map(assetRows.map((row) => [row.symbol, row]));
  const assets = SYMBOLS.map((symbol): BriefAsset => {
    const row = currentBySymbol.get(symbol);
    if (!row) {
      return {
        symbol,
        name: symbol,
        registered: false,
        active: false,
        dex_price_usd: null,
        deviation_bps: null,
        total_liquidity_usd: null,
        dominance_pct: null,
        score: null,
        status: "Unknown",
        freshness: "unavailable",
        freshness_label: "Unavailable",
        age_seconds: null,
        captured_at: null,
        protocol_guardrail_label: "Evidence unavailable",
        guardrail_action: "Evidence unavailable",
        recommended_supply_cap_usd: null,
        suggested_max_ltv_pct: null,
        suggested_liquidation_threshold_pct: null,
      };
    }
    const capturedAt = date(row.captured_at);
    const observed = getSnapshotFreshness(capturedAt, now.valueOf());
    const invalidFuture = capturedAt !== null
      && capturedAt.valueOf() > now.valueOf() + FUTURE_TIMESTAMP_TOLERANCE_SEC * 1000;
    const stale = observed.freshness === "stale";
    const active = row.is_active;
    const observedStatus = healthStatus(row.status);
    const status = !active || stale ? "Unknown" : observedStatus;
    const observedPrice = number(row.dex_price_usd);
    const parameters = protocolParameters(row.signal_scores_json);
    const parameterNumber = (key: string): number | null => {
      const value = parameters[key];
      if (typeof value === "number" && Number.isFinite(value)) return value;
      if (typeof value === "string") {
        const parsed = Number(value);
        return Number.isFinite(parsed) ? parsed : null;
      }
      return null;
    };
    return {
      symbol,
      name: row.name,
      registered: true,
      active,
      dex_price_usd: observedPrice,
      deviation_bps: observedPrice === null ? null : (observedPrice - 1) * 10_000,
      total_liquidity_usd: number(row.total_liquidity_usd),
      dominance_pct: number(row.worst_pool_dominance_pct),
      score: !active || stale || status === "Unknown"
        ? null
        : number(row.peg_health_score),
      status,
      freshness: observed.freshness,
      freshness_label: invalidFuture
        ? "Invalid future timestamp"
        : observed.freshness === "fresh"
          ? "Fresh"
          : observed.freshness === "delayed"
            ? "Delayed (cron jitter)"
            : "Stale",
      age_seconds: observed.snapshot_age_sec,
      captured_at: iso(row.captured_at),
      protocol_guardrail_label: protocolGuardrailLabel(row.signal_scores_json),
      guardrail_action:
        typeof parameters.guardrail_action === "string"
          ? parameters.guardrail_action
          : "Evidence unavailable",
      recommended_supply_cap_usd: parameterNumber("recommended_supply_cap_usd"),
      suggested_max_ltv_pct: parameterNumber("suggested_max_ltv_pct"),
      suggested_liquidation_threshold_pct: parameterNumber(
        "suggested_liquidation_threshold_pct",
      ),
    };
  });
  const runTimes = runs
    .map((run) => date(run.started_at)?.valueOf() ?? null)
    .filter((value): value is number => value !== null)
    .sort((left, right) => left - right);
  const cadence = runTimes.slice(1).map((value, index) => (value - runTimes[index]) / 60_000)
    .filter((value) => value > 0);
  const runStatusCounts: Record<string, number> = {};
  for (const run of runs) {
    runStatusCounts[run.status] = (runStatusCounts[run.status] ?? 0) + 1;
  }
  const observedTimes = [
    ...snapshots.map((row) => date(row.captured_at)?.valueOf() ?? null),
    ...runTimes,
  ].filter((value): value is number => value !== null);
  const windowStart = observedTimes.length
    ? new Date(Math.min(...observedTimes))
    : requestedStart;
  const signalCoverage = SIGNALS.map(([key, label]) => ({
    key,
    label,
    available: snapshots.filter((row) => signalAvailable(row.signal_scores_json, key)).length,
    observed: snapshots.length,
  }));
  const normalizedSnapshots = snapshots.map((row) => ({
    ...row,
    captured_at: iso(row.captured_at),
  }));
  const normalizedAlerts: BriefAlert[] = alerts.map((row) => ({
    symbol: row.symbol,
    triggered_at: iso(row.triggered_at),
    severity: row.severity,
    previous_status: row.previous_status,
    new_status: row.new_status,
    peg_health_score: number(row.peg_health_score),
    trigger_reason: row.trigger_reason,
  }));
  const sortedCadence = [...cadence].sort((left, right) => left - right);
  const medianCadence = sortedCadence.length
    ? sortedCadence.length % 2
      ? sortedCadence[Math.floor(sortedCadence.length / 2)]
      : (sortedCadence[sortedCadence.length / 2 - 1] + sortedCadence[sortedCadence.length / 2]) / 2
    : null;
  const partial: Omit<WeeklyBrief, "markdown"> = {
    generated_at: now.toISOString(),
    window_start: windowStart.toISOString(),
    window_end: now.toISOString(),
    requested_window_start: requestedStart.toISOString(),
    snapshot_count: snapshots.length,
    assets,
    price_changes: changeRows(normalizedSnapshots, "dex_price_usd"),
    liquidity_changes: changeRows(normalizedSnapshots, "total_liquidity_usd"),
    dominance_changes: changeRows(normalizedSnapshots, "worst_pool_dominance_pct"),
    run_count: runs.length,
    run_status_counts: runStatusCounts,
    average_cadence_minutes: cadence.length
      ? cadence.reduce((sum, value) => sum + value, 0) / cadence.length
      : null,
    median_cadence_minutes: medianCadence,
    signal_coverage: signalCoverage,
    alerts: normalizedAlerts,
    alert_count: number(countRows[0]?.alert_count ?? null) ?? 0,
    attribution: ATTRIBUTION,
  };
  return { ...partial, markdown: renderMarkdown(partial) };
}
