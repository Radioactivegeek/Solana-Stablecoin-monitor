import "server-only";

import { getDb } from "@/lib/db";
import { getSnapshotFreshness } from "@/lib/freshness";

export type HealthStatus = "Normal" | "Watch" | "Warning" | "Critical" | "Unknown";
export type { Freshness } from "@/lib/freshness";
export type JsonRecord = Record<string, unknown>;

type DbTime = Date | string | null;
type DbNumeric = number | string | null;

interface OverviewAssetRow {
  id: number;
  symbol: string;
  name: string;
  mint_address: string | null;
  decimals: number | null;
  mint_authority_active: boolean | null;
  freeze_authority_active: boolean | null;
  dex_price_usd: DbNumeric;
  oracle_price_usd: DbNumeric;
  oracle_age_sec: DbNumeric;
  dex_oracle_spread_pct: DbNumeric;
  total_liquidity_usd: DbNumeric;
  liquidity_24h_change_pct: DbNumeric;
  worst_pool_dominance_pct: DbNumeric;
  worst_pool_zscore: DbNumeric;
  top10_holder_share_pct: DbNumeric;
  peg_health_score: DbNumeric;
  status: HealthStatus;
  signal_scores_json: JsonRecord;
  captured_at: DbTime;
}

interface CollectorSummaryRow {
  id: number | null;
  started_at: DbTime;
  completed_at: DbTime;
  status: string | null;
  runs_24h: number | string;
  cadence_minutes: DbNumeric;
  alerts_24h: number | string;
}

interface AlertRow {
  id: number;
  symbol: string;
  triggered_at: DbTime;
  severity: string;
  previous_status: string | null;
  new_status: string;
  peg_health_score: DbNumeric;
  trigger_reason: string;
  consecutive_breaches: number;
  telegram_delivered: boolean;
  discord_delivered: boolean;
}

interface AssetRow {
  id: number;
  symbol: string;
  name: string;
  mint_address: string | null;
  decimals: number | null;
  mint_authority_active: boolean | null;
  freeze_authority_active: boolean | null;
  pyth_feed_id: string | null;
}

interface SnapshotRow {
  dex_price_usd: DbNumeric;
  oracle_price_usd: DbNumeric;
  oracle_confidence_usd: DbNumeric;
  oracle_age_sec: DbNumeric;
  dex_oracle_spread_pct: DbNumeric;
  total_liquidity_usd: DbNumeric;
  liquidity_24h_change_pct: DbNumeric;
  worst_pool_dominance_pct: DbNumeric;
  worst_pool_zscore: DbNumeric;
  top10_holder_share_pct: DbNumeric;
  top10_holder_delta_pts: DbNumeric;
  signal_scores_json: JsonRecord;
  peg_health_score: DbNumeric;
  status: HealthStatus;
  captured_at: DbTime;
}

interface HistoryRow {
  captured_at: DbTime;
  dex_price_usd: DbNumeric;
  peg_health_score: DbNumeric;
  status: HealthStatus;
  total_liquidity_usd: DbNumeric;
}

interface PoolRow {
  pool_address: string;
  dex_name: string | null;
  base_symbol: string | null;
  quote_symbol: string | null;
  is_canary_pool: boolean;
  price_usd: DbNumeric;
  liquidity_usd: DbNumeric;
  volume_24h_usd: DbNumeric;
  base_reserve: DbNumeric;
  quote_reserve: DbNumeric;
  dominance_pct: DbNumeric;
  captured_at: DbTime;
  source: string | null;
}

interface HolderRow {
  top10_share_pct: DbNumeric;
  captured_at: DbTime;
}

interface RunHistoryRow {
  id: number;
  started_at: DbTime;
  completed_at: DbTime;
  status: string;
  assets_processed: number;
  error_summary: string | null;
}

function numeric(value: DbNumeric): number | null {
  if (value === null) return null;
  const result = Number(value);
  return Number.isFinite(result) ? result : null;
}

function isoTime(value: DbTime): string | null {
  if (value === null) return null;
  const date = value instanceof Date ? value : new Date(value);
  return Number.isNaN(date.valueOf()) ? null : date.toISOString();
}

function mapAlert(row: AlertRow) {
  return {
    id: row.id,
    symbol: row.symbol,
    triggered_at: isoTime(row.triggered_at),
    severity: row.severity,
    previous_status: row.previous_status,
    new_status: row.new_status,
    peg_health_score: numeric(row.peg_health_score),
    trigger_reason: row.trigger_reason,
    consecutive_breaches: row.consecutive_breaches,
    telegram_delivered: row.telegram_delivered,
    discord_delivered: row.discord_delivered,
  };
}

export async function getOverviewData() {
  const db = getDb();
  const now = Date.now();
  const assetRows = await db<OverviewAssetRow[]>`
      SELECT
        s.id, s.symbol, s.name, s.mint_address, s.decimals,
        s.mint_authority_active, s.freeze_authority_active,
        snap.dex_price_usd, snap.oracle_price_usd, snap.oracle_age_sec,
        snap.dex_oracle_spread_pct, snap.total_liquidity_usd,
        snap.liquidity_24h_change_pct, snap.worst_pool_dominance_pct,
        snap.worst_pool_zscore, snap.top10_holder_share_pct,
        snap.peg_health_score, COALESCE(snap.status, 'Unknown') AS status,
        COALESCE(snap.signal_scores_json, '{}'::jsonb) AS signal_scores_json,
        snap.captured_at
      FROM stablecoins s
      LEFT JOIN LATERAL (
        SELECT *
        FROM asset_snapshots a
        WHERE a.stablecoin_id = s.id
        ORDER BY a.captured_at DESC
        LIMIT 1
      ) snap ON TRUE
      WHERE s.is_active = TRUE
      ORDER BY s.symbol
    `;
  const summaryRows = await db<CollectorSummaryRow[]>`
      WITH recent_runs AS (
        SELECT id, started_at, completed_at, status,
          LAG(started_at) OVER (ORDER BY started_at) AS previous_started_at
        FROM collector_runs
        WHERE started_at >= now() - interval '24 hours'
      )
      SELECT
        (SELECT id FROM collector_runs ORDER BY started_at DESC LIMIT 1) AS id,
        (SELECT started_at FROM collector_runs ORDER BY started_at DESC LIMIT 1) AS started_at,
        (SELECT completed_at FROM collector_runs ORDER BY started_at DESC LIMIT 1) AS completed_at,
        (SELECT status FROM collector_runs ORDER BY started_at DESC LIMIT 1) AS status,
        (SELECT count(*) FROM recent_runs) AS runs_24h,
        (SELECT avg(extract(epoch FROM (started_at - previous_started_at)) / 60)
          FROM recent_runs WHERE previous_started_at IS NOT NULL) AS cadence_minutes,
        (SELECT count(*) FROM alerts WHERE triggered_at >= now() - interval '24 hours') AS alerts_24h
    `;
  const alertRows = await db<AlertRow[]>`
      SELECT a.id, s.symbol, a.triggered_at, a.severity, a.previous_status,
        a.new_status, a.peg_health_score, a.trigger_reason, a.consecutive_breaches,
        a.telegram_delivered, a.discord_delivered
      FROM alerts a
      JOIN stablecoins s ON s.id = a.stablecoin_id
      ORDER BY a.triggered_at DESC
      LIMIT 10
    `;

  const assets = assetRows.map((row) => {
    const capturedAt = isoTime(row.captured_at);
    const observedAge = getSnapshotFreshness(capturedAt, now);
    const status = observedAge.freshness === "stale"
      ? "Unknown"
      : row.status;
    const signals = row.signal_scores_json?.signals;
    const signalValues = typeof signals === "object" && signals !== null
      ? Object.values(signals as Record<string, unknown>)
      : [];
    const availableSignals = signalValues.filter((signal) =>
      typeof signal === "object" && signal !== null && (signal as JsonRecord).available === true,
    ).length;
    const breachedSignals = numeric(
      (row.signal_scores_json?.breached_signal_count as DbNumeric | undefined) ?? null,
    );
    return {
      symbol: row.symbol,
      name: row.name,
      mint_address: row.mint_address,
      decimals: row.decimals,
      mint_authority_active: row.mint_authority_active,
      freeze_authority_active: row.freeze_authority_active,
      dex_price_usd: numeric(row.dex_price_usd),
      deviation_bps: numeric(row.dex_price_usd) === null
        ? null
        : (numeric(row.dex_price_usd)! - 1) * 10_000,
      oracle_price_usd: numeric(row.oracle_price_usd),
      oracle_age_sec: numeric(row.oracle_age_sec),
      dex_oracle_spread_pct: numeric(row.dex_oracle_spread_pct),
      total_liquidity_usd: numeric(row.total_liquidity_usd),
      liquidity_24h_change_pct: numeric(row.liquidity_24h_change_pct),
      worst_pool_dominance_pct: numeric(row.worst_pool_dominance_pct),
      worst_pool_zscore: numeric(row.worst_pool_zscore),
      top10_holder_share_pct: numeric(row.top10_holder_share_pct),
      score: status === "Unknown" ? null : numeric(row.peg_health_score),
      status,
      signal_scores_json: row.signal_scores_json,
      available_signal_count: observedAge.freshness === "stale" ? 0 : availableSignals,
      breached_signal_count: observedAge.freshness === "stale" ? null : breachedSignals,
      captured_at: capturedAt,
      freshness: observedAge.freshness,
      snapshot_age_sec: observedAge.snapshot_age_sec,
    };
  });

  const summary = summaryRows[0];
  return {
    generated_at: new Date(now).toISOString(),
    data_as_of: assets.reduce<string | null>((latest, asset) => {
      if (!asset.captured_at) return latest;
      return !latest || asset.captured_at > latest ? asset.captured_at : latest;
    }, null),
    freshness_policy: {
      fresh_through_minutes: 20,
      delayed_through_minutes: 60,
      delayed_label: "Delayed (cron jitter)",
      stale_after_minutes: 60,
    },
    assets,
    collector_run: summary
      ? {
          id: summary.id,
          started_at: isoTime(summary.started_at),
          completed_at: isoTime(summary.completed_at),
          status: summary.status,
          runs_24h: Number(summary.runs_24h),
          observed_cadence_minutes: numeric(summary.cadence_minutes),
          alerts_24h: Number(summary.alerts_24h),
        }
      : null,
    recent_alerts: alertRows.map(mapAlert),
    attribution: "Data by CoinGecko API",
  };
}

export async function getAssetData(symbol: string) {
  const db = getDb();
  const assets = await db<AssetRow[]>`
    SELECT id, symbol, name, mint_address, decimals,
      mint_authority_active, freeze_authority_active, pyth_feed_id
    FROM stablecoins
    WHERE is_active = TRUE AND lower(symbol) = lower(${symbol})
    LIMIT 1
  `;
  const asset = assets[0];
  if (!asset) return null;

  const snapshots = await db<SnapshotRow[]>`
      SELECT dex_price_usd, oracle_price_usd, oracle_confidence_usd,
        oracle_age_sec, dex_oracle_spread_pct, total_liquidity_usd,
        liquidity_24h_change_pct, worst_pool_dominance_pct, worst_pool_zscore,
        top10_holder_share_pct, top10_holder_delta_pts, signal_scores_json,
        peg_health_score, status, captured_at
      FROM asset_snapshots
      WHERE stablecoin_id = ${asset.id}
      ORDER BY captured_at DESC
      LIMIT 1
    `;
  const historyRows = await db<HistoryRow[]>`
      SELECT captured_at, dex_price_usd, peg_health_score, status, total_liquidity_usd
      FROM asset_snapshots
      WHERE stablecoin_id = ${asset.id}
        AND captured_at >= now() - interval '7 days'
      ORDER BY captured_at DESC
      LIMIT 500
    `;
  const poolRows = await db<PoolRow[]>`
      SELECT p.pool_address, p.dex_name, p.base_symbol, p.quote_symbol,
        p.is_canary_pool, ps.price_usd, ps.liquidity_usd, ps.volume_24h_usd,
        ps.base_reserve, ps.quote_reserve, ps.dominance_pct, ps.captured_at, ps.source
      FROM pools p
      LEFT JOIN LATERAL (
        SELECT price_usd, liquidity_usd, volume_24h_usd, base_reserve,
          quote_reserve, dominance_pct, captured_at, source
        FROM pool_snapshots
        WHERE pool_id = p.id
        ORDER BY captured_at DESC
        LIMIT 1
      ) ps ON TRUE
      WHERE p.stablecoin_id = ${asset.id}
      ORDER BY p.is_canary_pool, p.pool_address
    `;
  const holderRows = await db<HolderRow[]>`
      SELECT top10_share_pct, captured_at
      FROM holder_snapshots
      WHERE stablecoin_id = ${asset.id}
      ORDER BY captured_at DESC
      LIMIT 1
    `;
  const alertRows = await db<AlertRow[]>`
      SELECT a.id, s.symbol, a.triggered_at, a.severity, a.previous_status,
        a.new_status, a.peg_health_score, a.trigger_reason, a.consecutive_breaches,
        a.telegram_delivered, a.discord_delivered
      FROM alerts a
      JOIN stablecoins s ON s.id = a.stablecoin_id
      WHERE a.stablecoin_id = ${asset.id}
      ORDER BY a.triggered_at DESC
      LIMIT 20
    `;

  const snapshot = snapshots[0] ?? null;
  const snapshotCapturedAt = snapshot ? isoTime(snapshot.captured_at) : null;
  const observedAge = getSnapshotFreshness(snapshotCapturedAt);
  const snapshotIsStale = observedAge.freshness === "stale";
  const pools = poolRows.map((row) => {
    const liquidity = numeric(row.liquidity_usd);
    const impactDepthEstimates = [1, 3, 5].map((impactPct) => ({
      price_impact_pct: impactPct,
      estimated_depth_usd: liquidity === null
        ? null
        : (liquidity / 2) * (Math.sqrt(1 + impactPct / 100) - 1),
      is_estimate: true,
      estimate_method: "TVL-based constant-product approximation; CLMM ticks and executable routing are not modeled.",
    }));
    return {
      pool_address: row.pool_address,
      dex_name: row.dex_name,
      base_symbol: row.base_symbol,
      quote_symbol: row.quote_symbol,
      is_canary_pool: row.is_canary_pool,
      below_scoring_minimum: liquidity !== null && liquidity < 100_000,
      price_usd: numeric(row.price_usd),
      liquidity_usd: liquidity,
      volume_24h_usd: numeric(row.volume_24h_usd),
      base_reserve: numeric(row.base_reserve),
      quote_reserve: numeric(row.quote_reserve),
      dominance_pct: numeric(row.dominance_pct),
      captured_at: isoTime(row.captured_at),
      source: row.source,
      impact_depth_estimates: impactDepthEstimates,
    };
  });

  return {
    asset: {
      symbol: asset.symbol,
      name: asset.name,
      mint_address: asset.mint_address,
      decimals: asset.decimals,
      mint_authority_active: asset.mint_authority_active,
      freeze_authority_active: asset.freeze_authority_active,
      pyth_feed_id: asset.pyth_feed_id,
    },
    snapshot: snapshot
      ? {
          ...snapshot,
          dex_price_usd: numeric(snapshot.dex_price_usd),
          oracle_price_usd: numeric(snapshot.oracle_price_usd),
          oracle_confidence_usd: numeric(snapshot.oracle_confidence_usd),
          oracle_age_sec: numeric(snapshot.oracle_age_sec),
          dex_oracle_spread_pct: numeric(snapshot.dex_oracle_spread_pct),
          total_liquidity_usd: numeric(snapshot.total_liquidity_usd),
          liquidity_24h_change_pct: numeric(snapshot.liquidity_24h_change_pct),
          worst_pool_dominance_pct: numeric(snapshot.worst_pool_dominance_pct),
          worst_pool_zscore: numeric(snapshot.worst_pool_zscore),
          top10_holder_share_pct: numeric(snapshot.top10_holder_share_pct),
          top10_holder_delta_pts: numeric(snapshot.top10_holder_delta_pts),
          peg_health_score: snapshotIsStale ? null : numeric(snapshot.peg_health_score),
          status: snapshotIsStale ? "Unknown" : snapshot.status,
          captured_at: snapshotCapturedAt,
        }
      : null,
    snapshot_freshness: observedAge.freshness,
    snapshot_age_sec: observedAge.snapshot_age_sec,
    history: historyRows.reverse().map((row) => ({
      captured_at: isoTime(row.captured_at),
      dex_price_usd: numeric(row.dex_price_usd),
      score: numeric(row.peg_health_score),
      status: row.status,
      total_liquidity_usd: numeric(row.total_liquidity_usd),
    })),
    pools,
    holder_snapshot: holderRows[0]
      ? {
          top10_share_pct: numeric(holderRows[0].top10_share_pct),
          captured_at: isoTime(holderRows[0].captured_at),
        }
      : null,
    recent_alerts: alertRows.map(mapAlert),
    attribution: "Data by CoinGecko API",
  };
}

export async function getMethodologyData() {
  const db = getDb();
  const runs = await db<RunHistoryRow[]>`
    SELECT id, started_at, completed_at, status, assets_processed, error_summary
    FROM collector_runs
    ORDER BY started_at DESC
    LIMIT 20
  `;

  return {
    methodology_version: "1.1",
    score_range: { min: 0, max: 100, higher_is_healthier: true },
    weights: {
      price_deviation: 35,
      pool_skew: 25,
      liquidity_drop: 15,
      oracle_health: 15,
      holder_concentration: 10,
    },
    thresholds: {
      price_deviation_pct: { watch: 0.3, warning: 0.75, critical: 1.5 },
      pool_skew: {
        watch_zscore: 2,
        warning_zscore: 3,
        critical_zscore: 4,
        warning_dominance_pct: 75,
        critical_dominance_pct: 85,
        minimum_pool_liquidity_usd: 100_000,
        baseline_observations: 24,
      },
      liquidity_drop_pct: { watch: -20, warning: -35, critical: -50 },
      oracle: { watch_spread_pct: 0.25, warning_spread_pct: 0.5, critical_spread_pct: 1 },
      holder_delta_points: { watch: 0, warning: 5, critical: 10 },
    },
    dashboard_freshness: {
      fresh_through_minutes: 20,
      delayed_through_minutes: 60,
      delayed_label: "Delayed (cron jitter)",
      stale_after_minutes: 60,
      stale_behavior: "Force displayed status to Unknown and score to null.",
    },
    alert_rules: {
      consecutive_readings: 2,
      cooldown_minutes: 60,
      alertable_tiers: ["Warning", "Critical"],
      cooldown_scope: "Latest alert per asset; Warning-to-Critical escalation bypasses cooldown.",
      watch_behavior: "Watch is displayed in dashboards and briefs but does not trigger push alerts.",
      hysteresis: "Two consecutive recovery readings; each active cause must clear its documented recovery margin.",
    },
    protocol_risk_guidance: {
      scope: "Deterministic economic/logic failure pattern classification for decision support; not smart-contract auditing or exploit detection.",
      vectors: [
        {
          id: "oracle_lag_borrow_arbitrage",
          label: "Oracle-Lag Borrow Arbitrage",
          trigger: "Fresh Pyth age at least 2× heartbeat, DEX/oracle spread at least 0.25%, or elevated stable-pool skew while the DEX price signal remains Normal.",
          lending_guardrail: "Consider minimum-of-DEX-and-oracle collateral marks or a borrow-cap freeze/restriction under protocol policy.",
          issuer_guardrail: "Review issuer mint/redeem operations against current DEX/oracle divergence.",
        },
        {
          id: "liquidation_exit_liquidity_trap",
          label: "Liquidation Exit-Liquidity Trap",
          trigger: "Observed 24-hour tracked-liquidity decline of at least 20% or elevated eligible stable-pool skew.",
          lending_guardrail: "Review lower maximum LTV, tighter supply/borrow caps, and liquidation incentives against actual market depth.",
          issuer_guardrail: "Review redemption and market-support capacity; depth values are estimates, not executable liquidity.",
        },
        {
          id: "canary_pool_pre_depeg_drain",
          label: "Canary-Pool Pre-Depeg Drain",
          trigger: "Observed designated-canary or sub-$100k stable-pool reserve dominance of at least 75%.",
          lending_guardrail: "Heighten monitoring and review whether small-pool signals warrant temporary risk limits.",
          issuer_guardrail: "Review redemption-queue assumptions and operational readiness.",
        },
        {
          id: "concentration_authority_tail_risk",
          label: "Concentration & Authority Tail Risk",
          trigger: "A positive top-10 holder-share delta or registry metadata reports active mint/freeze authority.",
          lending_guardrail: "Review vault isolation and collateral/counterparty concentration limits.",
          issuer_guardrail: "Review mint/freeze authority controls and emergency redemption procedures.",
        },
        {
          id: "normal_baseline",
          label: "Normal Baseline",
          trigger: "Overall status is Normal.",
          lending_guardrail: "Maintain institution-approved standard lending parameters; do not treat unknown vectors as clear.",
          issuer_guardrail: "Continue baseline operations only under current controls; unknown vectors remain unassessed.",
        },
      ],
      unknown_policy: "Unavailable or stale signal evidence remains Unknown and is never represented as a clear vector.",
      disclaimer: "Decision-support guardrails are not smart-contract audits, exploit findings, or guarantees of loss prevention.",
    },
    calibration_note:
      "Only price deviation ≥1.50% or a confirmed fresh DEX/Pyth spread ≥1.00% unilaterally forces Critical. Stable-pool skew is liquidity-weighted, sub-$100k pools are canaries, and pool-only escalation is capped at Watch during bootstrap and Warning after a baseline confirms z ≥3.",
    limitations: [
      "Flags observable stress within the polling interval; it is not exploit detection or insurance.",
      "The monitor is read-only and cannot move funds.",
      "Null and stale observations remain unavailable; optional-signal weights are renormalized.",
      "Pool depth figures are liquidity-derived estimates, not executable quotes.",
    ],
    sources: [
      "CoinGecko Onchain API — primary market and pool data",
      "Pyth Hermes REST — supporting oracle verification",
      "Helius Solana RPC — read-only reserve verification",
    ],
    uptime_history: runs.map((run) => ({
      id: run.id,
      started_at: isoTime(run.started_at),
      completed_at: isoTime(run.completed_at),
      status: run.status,
      assets_processed: run.assets_processed,
      error_summary: run.error_summary,
    })),
    attribution: "Data by CoinGecko API",
  };
}
