import type { Metadata } from "next";
import Link from "next/link";
import { AlertTriangle, Clock3, Database, FileText } from "lucide-react";
import { CopyMarkdownButton } from "@/components/CopyMarkdownButton";
import { StatusBadge } from "@/components/StatusBadge";
import { Card, CardContent } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { getWeeklyBrief, type BriefChange } from "@/lib/brief";
import { logApiFailure } from "@/lib/api-response";
import {
  formatCount,
  formatDateTime,
  formatPercent,
  formatPrice,
  formatUsd,
} from "@/lib/format";

export const dynamic = "force-dynamic";

export const metadata: Metadata = { title: "Weekly Protocol Risk Brief" };

function ChangeList({
  title,
  changes,
  kind,
}: {
  title: string;
  changes: BriefChange[];
  kind: "price" | "liquidity" | "dominance";
}) {
  return (
    <section className="brief-change-section">
      <h3>{title}</h3>
      {changes.length ? (
        <ul className="brief-change-list">
          {changes.map((change) => {
            const delta = kind === "price"
              ? `${change.delta * 10_000 >= 0 ? "+" : ""}${(change.delta * 10_000).toFixed(2)} bps`
              : kind === "dominance"
                ? `${change.delta >= 0 ? "+" : ""}${change.delta.toFixed(2)} pp`
                : `${formatUsd(change.delta)}${change.start ? ` (${change.delta / Math.abs(change.start) * 100 >= 0 ? "+" : ""}${(change.delta / Math.abs(change.start) * 100).toFixed(1)}%)` : ""}`;
            const start = kind === "price"
              ? formatPrice(change.start)
              : kind === "dominance"
                ? formatPercent(change.start)
                : formatUsd(change.start);
            const end = kind === "price"
              ? formatPrice(change.end)
              : kind === "dominance"
                ? formatPercent(change.end)
                : formatUsd(change.end);
            return (
              <li key={`${kind}-${change.symbol}`}>
                <strong>{change.symbol}</strong>
                <span className="font-mono tabular-nums">{start} → {end}</span>
                <span className="brief-change-delta font-mono tabular-nums">{delta}</span>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="brief-muted">Insufficient comparable non-null observations in this window.</p>
      )}
    </section>
  );
}

export default async function WeeklyBriefPage() {
  let brief: Awaited<ReturnType<typeof getWeeklyBrief>>;
  try {
    brief = await getWeeklyBrief();
  } catch (error) {
    logApiFailure("/brief", error);
    return (
      <main className="workspace brief-page">
        <header className="page-heading">
          <div>
            <p className="page-kicker">Protocol and issuer reporting</p>
            <h1>Weekly Protocol Risk Brief</h1>
          </div>
        </header>
        <Card className="brief-error" role="status">
          <AlertTriangle size={18} aria-hidden="true" />
          <div>
            <strong>Live brief unavailable</strong>
            <p>Supabase could not provide the latest report. No cached or fabricated values are shown.</p>
          </div>
        </Card>
      </main>
    );
  }

  const statusCounts = brief.assets.reduce<Record<string, number>>((counts, asset) => {
    counts[asset.status] = (counts[asset.status] ?? 0) + 1;
    return counts;
  }, {});

  const distinctAlerts: typeof brief.alerts = [];
  const seenAlerts = new Set<string>();
  for (const alert of brief.alerts) {
    const key = `${alert.symbol}|${alert.new_status}|${alert.trigger_reason}`;
    if (seenAlerts.has(key)) continue;
    seenAlerts.add(key);
    distinctAlerts.push(alert);
    if (distinctAlerts.length >= 5) break;
  }

  return (
    <main className="workspace brief-page">
      <header className="page-heading brief-heading">
        <div>
          <p className="page-kicker">Issuer, lending, and depeg-risk review · live observations</p>
          <h1>Weekly Protocol Risk Brief</h1>
          <p className="page-description">
            A seven-day view for stablecoin issuers, lending and borrowing protocols, vault curators,
            and depeg risk analysts. Persisted observations are shown as recorded; gaps remain explicit.
          </p>
        </div>
        <CopyMarkdownButton markdown={brief.markdown} />
      </header>

      <section className="brief-summary-row" aria-label="Brief collection window">
        <Card className="brief-window">
          <Clock3 size={17} aria-hidden="true" />
          <div>
            <span className="kpi-label">Available collection window</span>
            <strong className="font-mono tabular-nums">{formatDateTime(brief.window_start)} — {formatDateTime(brief.window_end)}</strong>
          </div>
        </Card>
        <Card className="brief-window">
          <Database size={17} aria-hidden="true" />
          <div>
            <span className="kpi-label">Generated from</span>
            <strong className="font-mono tabular-nums">{formatCount(brief.snapshot_count)} asset snapshots · {brief.run_count} actual collector runs</strong>
          </div>
        </Card>
        <Card className="brief-window">
          <FileText size={17} aria-hidden="true" />
          <div>
            <span className="kpi-label">Latest generation</span>
            <strong className="font-mono tabular-nums">{formatDateTime(brief.generated_at)}</strong>
          </div>
        </Card>
      </section>

      <section className="brief-status-strip" aria-label="Current status summary">
        {(["Critical", "Warning", "Watch", "Unknown", "Normal"] as const).map((status) => (
          <div className="brief-status-count" key={status}>
            <StatusBadge status={status} />
            <strong className="font-mono tabular-nums">{statusCounts[status] ?? 0}</strong>
          </div>
        ))}
      </section>

      <section className="section-block" aria-labelledby="brief-assets-heading">
        <div className="section-heading">
          <div>
            <h2 id="brief-assets-heading">Current status · seven tracked assets</h2>
            <p>Latest stored observation per registry entry. Stale values are labelled and score/status are forced to Unknown.</p>
          </div>
        </div>
        <Card className="overflow-hidden">
          <CardContent className="p-0">
            <Table className="brief-table">
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead>Symbol</TableHead>
                  <TableHead>DEX Price</TableHead>
                  <TableHead>vs. $1.00</TableHead>
                  <TableHead>Tracked Liquidity</TableHead>
                  <TableHead>Suggested Max LTV</TableHead>
                  <TableHead>Supply Cap</TableHead>
                  <TableHead>Peg-Health Score</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Freshness</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {brief.assets.map((asset) => (
                  <TableRow key={asset.symbol}>
                    <TableCell className="font-semibold text-foreground">{asset.symbol}</TableCell>
                    <TableCell className="font-mono tabular-nums">{formatPrice(asset.dex_price_usd)}</TableCell>
                    <TableCell className="font-mono tabular-nums">
                      {asset.deviation_bps === null ? "—" : `${asset.deviation_bps >= 0 ? "+" : ""}${asset.deviation_bps.toFixed(2)} bps`}
                    </TableCell>
                    <TableCell className="font-mono tabular-nums">{formatUsd(asset.total_liquidity_usd)}</TableCell>
                    <TableCell className="font-mono tabular-nums">
                      {asset.suggested_max_ltv_pct === null ? "Pause" : `${asset.suggested_max_ltv_pct}%`}
                    </TableCell>
                    <TableCell className="font-mono tabular-nums">{formatUsd(asset.recommended_supply_cap_usd)}</TableCell>
                    <TableCell className="font-mono tabular-nums">{asset.score === null ? "—" : `${asset.score.toFixed(1)}/100`}</TableCell>
                    <TableCell><StatusBadge status={asset.status} /></TableCell>
                    <TableCell>
                      <span className={`brief-freshness brief-freshness-${asset.freshness}`}>
                        {asset.freshness_label}
                        {asset.age_seconds === null ? "" : ` · ${Math.floor(asset.age_seconds / 60)}m old`}
                      </span>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </section>

      <section className="section-block" aria-labelledby="brief-guardrails-heading">
        <div className="section-heading">
          <div>
            <h2 id="brief-guardrails-heading">Protocol &amp; issuer guardrail review</h2>
            <p>Potential economic failure patterns and parameter review prompts; missing evidence remains unscored.</p>
          </div>
        </div>
        <Card className="brief-guardrail-panel">
          <ul className="brief-guardrail-list">
            {brief.assets.map((asset) => (
              <li key={asset.symbol}>
                <strong>{asset.symbol}</strong>
                <StatusBadge status={asset.status} />
                <span>{asset.protocol_guardrail_label}</span>
              </li>
            ))}
          </ul>
          <p className="brief-muted">
            Decision-support guardrails are not smart-contract audits, exploit findings, or guarantees of loss prevention.
          </p>
        </Card>
      </section>

      <section className="section-block" aria-labelledby="brief-changes-heading">
        <div className="section-heading">
          <div>
            <h2 id="brief-changes-heading">Notable changes &amp; stress events</h2>
            <p>First-to-last comparison of observed non-null values in the requested trailing seven-day window; no gaps are filled.</p>
          </div>
          <span className="section-side-note font-mono">{brief.alert_count} recorded alert{brief.alert_count === 1 ? "" : "s"}</span>
        </div>
        <div className="brief-change-grid">
          <Card className="brief-change-panel">
            <ChangeList title="Largest DEX price shifts" changes={brief.price_changes} kind="price" />
            <ChangeList title="Largest liquidity shifts" changes={brief.liquidity_changes} kind="liquidity" />
          </Card>
          <Card className="brief-alert-panel" aria-labelledby="brief-alert-heading">
            <h3 id="brief-alert-heading">Recent distinct alerts</h3>
            {distinctAlerts.length ? (
              <ol className="brief-alert-list">
                {distinctAlerts.map((alert, index) => (
                  <li key={`${alert.symbol}-${alert.triggered_at}-${index}`}>
                    <div className="brief-alert-top">
                      <strong>{alert.symbol}</strong>
                      <StatusBadge status={alert.severity === "Watch" ? "Watch" : alert.severity === "Critical" ? "Critical" : "Warning"} />
                    </div>
                    <p>{alert.previous_status ?? "—"} → {alert.new_status}; {alert.peg_health_score === null ? "score Unknown" : `score ${alert.peg_health_score.toFixed(1)}`}</p>
                    <p>{alert.trigger_reason}</p>
                    <time dateTime={alert.triggered_at ?? undefined}>{formatDateTime(alert.triggered_at)}</time>
                  </li>
                ))}
                {brief.alert_count > distinctAlerts.length ? (
                  <li className="brief-muted">Showing {distinctAlerts.length} distinct recent alerts out of {brief.alert_count} total in window.</li>
                ) : null}
              </ol>
            ) : (
              <div className="brief-empty-state">No alerts were recorded in the available reporting window.</div>
            )}
          </Card>
        </div>
      </section>

      <section className="section-block" aria-labelledby="brief-coverage-heading">
        <div className="section-heading">
          <div>
            <h2 id="brief-coverage-heading">Collector uptime &amp; data coverage</h2>
            <p>Actual timestamps and stored signal availability; cron schedule times are not treated as observed runs.</p>
          </div>
        </div>
        <div className="brief-coverage-grid">
          <Card className="brief-uptime-panel">
            <h3>Collector runs in window</h3>
            <strong className="brief-run-total font-mono tabular-nums">{brief.run_count}</strong>
            <dl>
              <div><dt>Succeeded</dt><dd>{brief.run_status_counts.succeeded ?? 0}</dd></div>
              <div><dt>Partial</dt><dd>{brief.run_status_counts.partial ?? 0}</dd></div>
              <div><dt>Failed</dt><dd>{brief.run_status_counts.failed ?? 0}</dd></div>
              <div><dt>Still running</dt><dd>{brief.run_status_counts.running ?? 0}</dd></div>
            </dl>
            <p className="brief-muted">
              {brief.average_cadence_minutes === null || brief.median_cadence_minutes === null
                ? "Not enough actual run timestamps to calculate cadence."
                : `Observed cadence: mean ${brief.average_cadence_minutes.toFixed(1)}m · median ${brief.median_cadence_minutes.toFixed(1)}m`}
            </p>
          </Card>
          <Card className="brief-signal-panel">
            <h3>Signal availability in stored snapshots</h3>
            {brief.signal_coverage.map((signal) => (
              <div className="brief-signal-row" key={signal.key}>
                <span>{signal.label}</span>
                <strong className="font-mono tabular-nums">{signal.available}/{signal.observed}</strong>
                <span>{signal.observed ? `${((signal.available / signal.observed) * 100).toFixed(0)}% available` : "No observations"}</span>
              </div>
            ))}
            <p className="brief-muted">
              Missing pillar fields count as unavailable, not zero. The six pillars are Peg Stability (25%), Exit Depth &amp; Slippage Curve (25%), Liquidity Health (20%), Sell Pressure (15%), Holder Risk (10%), and Cross-Pool Spread (5%).
            </p>
          </Card>
        </div>
      </section>

      <Card className="brief-disclaimer">
        <h2>Methodology &amp; limits</h2>
        <p>
          Methodology v2.0 uses a Gauntlet / Chaos Labs–aligned 0–100 health score; Peg Stability is required; missing or stale price evidence yields Unknown.
          Missing optional pillars are renormalized, while missing required evidence yields Unknown and a null score.
          Each asset carries a recommended max LTV, liquidation threshold, and supply cap scaled to its band (10× / 5× / 2× the 2% exit depth).
          Warning/Critical alerting uses two-reading persistence, hysteresis, and cooldowns.
        </p>
        <p>
          Economic-pattern guidance is not a smart-contract audit or exploit finding. This monitor flags stress within the polling interval; it is not insurance and cannot move funds.
          Price/liquidity changes are observations, not forecasts or executable quotes.
        </p>
        <p className="attribution-line">
          <Link href="/methodology">Full methodology and data credits</Link>
          <span>·</span>
          Data by CoinGecko API
        </p>
      </Card>

      <Card className="mt-4 p-0">
        <details className="brief-markdown-details mt-0">
          <summary>View generated Markdown source</summary>
          <pre>{brief.markdown}</pre>
        </details>
      </Card>
    </main>
  );
}
