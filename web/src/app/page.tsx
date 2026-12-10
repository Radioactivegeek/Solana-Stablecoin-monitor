import Link from "next/link";
import { ArrowDownRight, ArrowUpRight, ArrowUpRightFromSquare, Clock3, ShieldAlert } from "lucide-react";
import { StatusBadge } from "@/components/StatusBadge";
import { FreshnessBadge } from "@/components/FreshnessBadge";
import { getOverviewData, type HealthStatus, type JsonRecord } from "@/lib/data";
import { formatBps, formatCompactUsd, formatDateTime, formatPercent, formatPrice } from "@/lib/format";

export const dynamic = "force-dynamic";

const severityOrder: Record<HealthStatus, number> = {
  Critical: 0,
  Warning: 1,
  Watch: 2,
  Unknown: 3,
  Normal: 4,
};

const statusNames: HealthStatus[] = ["Critical", "Warning", "Watch", "Unknown", "Normal"];

function getSignalSummary(status: HealthStatus, signals: JsonRecord): string {
  if (status === "Unknown") {
    return "Core price or stable-pool evidence is unavailable or stale.";
  }
  const signalMap = signals.signals;
  if (typeof signalMap !== "object" || signalMap === null) {
    return "Signal detail has not been recorded.";
  }
  const entries = Object.entries(signalMap as Record<string, unknown>);
  const breached = entries
    .filter(([, value]) => {
      if (typeof value !== "object" || value === null) return false;
      const signal = value as JsonRecord;
      return signal.available === true && typeof signal.tier === "string" && signal.tier !== "Normal";
    })
    .map(([name]) => name.replaceAll("_", " "));
  if (breached.length) return `Breached: ${breached.join(", ")}.`;
  const unavailable = entries
    .filter(([, value]) => typeof value === "object" && value !== null && (value as JsonRecord).available === false)
    .map(([name]) => name.replaceAll("_", " "));
  return unavailable.length
    ? `No breached signals; unavailable: ${unavailable.join(", ")}.`
    : "No available signal crosses its current threshold.";
}

function getProtocolGuardrailLabel(
  status: HealthStatus,
  freshness: string,
  signals: JsonRecord,
): string {
  if (freshness === "stale") return "Source stale · evidence Unknown";
  const guidance = signals.protocol_risk_guidance;
  if (typeof guidance !== "object" || guidance === null || Array.isArray(guidance)) {
    return status === "Unknown" ? "Guardrail evidence unavailable" : "Guardrails not recorded";
  }
  const label = (guidance as JsonRecord).summary_label;
  return typeof label === "string" && label
    ? label
    : status === "Unknown"
      ? "Guardrail evidence unavailable"
      : "Guardrails not recorded";
}

function TrendValue({ value }: { value: number | null }) {
  if (value === null) return <span className="metric-subtle">No 24h baseline</span>;
  const Icon = value < 0 ? ArrowDownRight : ArrowUpRight;
  return (
    <span className={value < 0 ? "trend-negative" : "trend-positive"}>
      <Icon size={14} aria-hidden="true" />
      {formatPercent(value)}
    </span>
  );
}

export default async function OverviewPage() {
  let overview: Awaited<ReturnType<typeof getOverviewData>> | null = null;
  try {
    overview = await getOverviewData();
  } catch {
    overview = null;
  }

  if (!overview) {
    return (
      <main className="workspace">
        <div className="page-heading">
          <div>
            <p className="page-kicker">Solana stablecoin monitoring</p>
            <h1>Overview</h1>
          </div>
        </div>
        <div className="panel error-panel" role="status">
          <ShieldAlert size={20} aria-hidden="true" />
          <div>
            <strong>Live overview is unavailable</strong>
            <p>Database data could not be loaded. No status or price is inferred while the source is unavailable.</p>
          </div>
        </div>
      </main>
    );
  }

  const assets = [...overview.assets].sort((a, b) => severityOrder[a.status] - severityOrder[b.status]);
  const counts = Object.fromEntries(
    statusNames.map((status) => [status, overview.assets.filter((asset) => asset.status === status).length]),
  ) as Record<HealthStatus, number>;
  const run = overview.collector_run;

  return (
    <main className="workspace">
      <header className="page-heading overview-heading">
        <div>
          <p className="page-kicker">Solana stablecoin monitoring</p>
          <h1>Overview</h1>
          <p className="page-description">Observable peg and liquidity stress across the tracked asset set.</p>
        </div>
        <div className="as-of-tag"><Clock3 size={15} aria-hidden="true" /> Data as of {formatDateTime(overview.data_as_of)}</div>
      </header>

      <section className="kpi-grid" aria-label="Monitor summary">
        <div className="kpi-panel">
          <span className="kpi-label">Tracked assets</span>
          <strong className="kpi-value tabular-nums">{overview.assets.length}<small> / 7</small></strong>
          <span className="kpi-footnote">Active stablecoin registry</span>
        </div>
        <div className="kpi-panel kpi-status-panel">
          <span className="kpi-label">Status breakdown</span>
          <div className="status-counts">
            {statusNames.map((status) => (
              <span className="status-count" key={status}>
                <StatusBadge status={status} />
                <strong className="tabular-nums">{counts[status]}</strong>
              </span>
            ))}
          </div>
        </div>
        <div className="kpi-panel">
          <span className="kpi-label">Last collector run</span>
          <strong className="kpi-value kpi-time">{run ? formatDateTime(run.completed_at ?? run.started_at) : "Unavailable"}</strong>
          <span className="kpi-footnote">
            {run?.observed_cadence_minutes !== null && run?.observed_cadence_minutes !== undefined
              ? `Observed cadence ${run.observed_cadence_minutes.toFixed(1)} min`
              : run?.status ? `Run status: ${run.status}` : "No completed run recorded"}
          </span>
        </div>
        <div className="kpi-panel">
          <span className="kpi-label">Alerts · 24 hours</span>
          <strong className="kpi-value tabular-nums">{run?.alerts_24h ?? "—"}</strong>
          <span className="kpi-footnote">Persisted Warning and Critical events</span>
        </div>
      </section>

      <section className="section-block" aria-labelledby="heat-grid-heading">
        <div className="section-heading">
          <div>
            <h2 id="heat-grid-heading">Peg-health heat grid</h2>
            <p>Sorted by observed severity · select an asset to inspect its evidence.</p>
          </div>
          <span className="section-side-note">{overview.assets.length} tracked</span>
        </div>
        <div className="asset-grid">
          {assets.map((asset) => {
            const score = asset.score;
            const breachedCount = asset.breached_signal_count;
            const summary = getSignalSummary(asset.status, asset.signal_scores_json);
            const guardrailLabel = getProtocolGuardrailLabel(
              asset.status,
              asset.freshness,
              asset.signal_scores_json,
            );
            return (
              <Link className={`asset-card ${asset.status === "Unknown" ? "asset-card-unknown" : ""}`} href={`/assets/${encodeURIComponent(asset.symbol)}`} key={asset.symbol}>
                <div className="asset-card-top">
                  <div className="asset-title">
                    <span className="asset-symbol">{asset.symbol}</span>
                    <span className="asset-name">{asset.name}</span>
                  </div>
                  <div className="asset-status-stack">
                    <StatusBadge status={asset.status} />
                    <FreshnessBadge
                      freshness={asset.freshness}
                      ageSeconds={asset.snapshot_age_sec}
                    />
                  </div>
                </div>
                <div className="score-row">
                  <div>
                    <span className="field-label">Peg-health score</span>
                    <div className="score-number tabular-nums">{score === null ? "—" : score.toFixed(1)}<small>{score === null ? "" : " / 100"}</small></div>
                  </div>
                  <div className="signal-availability">
                    <strong className="tabular-nums">{asset.available_signal_count}/5</strong>
                    <span>available</span>
                    <small>{breachedCount === null ? "—" : breachedCount} breached</small>
                  </div>
                </div>
                <div className="score-track" aria-label={score === null ? "Score unavailable" : `Score ${score} out of 100`}>
                  <span className={`score-fill ${asset.status === "Unknown" ? "score-fill-unknown" : ""}`} style={{ width: `${score ?? 0}%` }} />
                </div>
                <div className="asset-stat-grid">
                  <div>
                    <span className="field-label">DEX price</span>
                    <strong className="tabular-nums">{formatPrice(asset.dex_price_usd)}</strong>
                    <small>{formatBps(asset.deviation_bps)} vs $1.00</small>
                  </div>
                  <div>
                    <span className="field-label">Stable-pair dominance</span>
                    <strong className="tabular-nums">{formatPercent(asset.worst_pool_dominance_pct)}</strong>
                    <small>Liquidity-weighted</small>
                  </div>
                  <div>
                    <span className="field-label">Tracked liquidity</span>
                    <strong className="tabular-nums">{formatCompactUsd(asset.total_liquidity_usd)}</strong>
                    <small>24h <TrendValue value={asset.liquidity_24h_change_pct} /></small>
                  </div>
                  <div>
                    <span className="field-label">Top-10 holder share</span>
                    <strong className="tabular-nums">{formatPercent(asset.top10_holder_share_pct)}</strong>
                    <small>Observed concentration</small>
                  </div>
                </div>
                <div className="asset-card-reason">
                  <span className="reason-mark" aria-hidden="true" />
                  <span>{summary}</span>
                </div>
                <div className="protocol-guardrail-pill">
                  <span>Protocol guardrail</span>
                  <strong>{guardrailLabel}</strong>
                </div>
                <span className="card-link-label">Inspect asset <ArrowUpRightFromSquare size={13} aria-hidden="true" /></span>
              </Link>
            );
          })}
        </div>
      </section>

      <section className="section-block alerts-section" aria-labelledby="recent-alerts-heading">
        <div className="section-heading">
          <div>
            <h2 id="recent-alerts-heading">Recent alerts</h2>
            <p>Most recent persisted status transitions.</p>
          </div>
          <span className="section-side-note">Last 10</span>
        </div>
        <div className="panel alerts-panel">
          {overview.recent_alerts.length === 0 ? (
            <div className="empty-state">
              <span className="empty-icon"><ShieldAlert size={18} aria-hidden="true" /></span>
              <div>
                <strong>No alerts recorded</strong>
                <p>No persisted alerts are available in the current data window.</p>
              </div>
            </div>
          ) : (
            <div className="alerts-list">
              {overview.recent_alerts.map((alert) => (
                <article className="alert-row" key={alert.id}>
                  <div className="alert-main">
                    <StatusBadge status={alert.new_status as HealthStatus} />
                    <div>
                      <strong><Link href={`/assets/${encodeURIComponent(alert.symbol)}`}>{alert.symbol}</Link> · {alert.new_status}</strong>
                      <p>{alert.trigger_reason}</p>
                    </div>
                  </div>
                  <div className="alert-meta">
                    <span className="tabular-nums">{alert.peg_health_score === null ? "Score unavailable" : `${alert.peg_health_score.toFixed(1)} / 100`}</span>
                    <time>{formatDateTime(alert.triggered_at)}</time>
                  </div>
                </article>
              ))}
            </div>
          )}
        </div>
      </section>

      <p className="attribution-line">Data by CoinGecko API <span>·</span> Pyth Hermes and Helius provide supporting verification.</p>
    </main>
  );
}
