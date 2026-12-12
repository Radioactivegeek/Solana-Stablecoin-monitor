import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { getMethodologyData } from "@/lib/data";
import { formatDateTime } from "@/lib/format";

export const dynamic = "force-dynamic";

export const metadata: Metadata = { title: "Methodology & data credits" };

function summarizeRunNote(run: { assets_processed: number; error_summary?: string | null }): string {
  const raw = run.error_summary?.trim();
  if (!raw) return `${run.assets_processed} assets scored · no issues`;
  const singleLine = raw.replace(/\s+/g, " ");
  return singleLine.length > 68 ? `${singleLine.slice(0, 65)}…` : singleLine;
}

const PILLAR_STEPS = [
  {
    step: "01",
    title: "Collect CoinGecko telemetry",
    body: "Each interval: batch token pricing, verified stable-pool reserves, 5m order flow, minute OHLCV, and top-20 holders for all 7 stablecoins.",
  },
  {
    step: "02",
    title: "Score six institutional pillars",
    body: "Peg 25% · Exit depth 25% · Liquidity 20% · Sell pressure 15% · Holder risk 10% · Cross-pool spread 5% combine into a 0–100 score.",
  },
  {
    step: "03",
    title: "Recommend protocol parameters",
    body: "Each band sets max LTV, liquidation threshold, and a depth-scaled supply cap. Two consecutive Warning/Critical readings trigger an alert.",
  },
];

const BANDS = [
  { tier: "Normal", score: "90–100", ltv: "90%", lt: "95%", cap: "10× depth" },
  { tier: "Watch", score: "75–89", ltv: "80%", lt: "90%", cap: "5× depth" },
  { tier: "Warning", score: "50–74", ltv: "60%", lt: "80%", cap: "2× depth" },
  { tier: "Critical", score: "< 50", ltv: "30%", lt: "60%", cap: "$0.00" },
];

export default async function MethodologyPage() {
  let methodology: Awaited<ReturnType<typeof getMethodologyData>> | null = null;
  try {
    methodology = await getMethodologyData();
  } catch {
    methodology = null;
  }

  const pillars = methodology?.pillars ?? [
    { id: "peg_stability", label: "Peg Stability", weight: 25, summary: "Reserve-weighted median price and 5m/15m/1h breach persistence." },
    { id: "exit_depth", label: "Exit Depth & Slippage Curve", weight: 25, summary: "$1M / $10M / $50M constant-product slippage and 2% depth." },
    { id: "liquidity_health", label: "Liquidity Health", weight: 20, summary: "Volume-to-liquidity turnover and 5m volume surge." },
    { id: "sell_pressure", label: "Sell Pressure", weight: 15, summary: "5m sell share, unique sellers, coordinated-sell cap." },
    { id: "holder_risk", label: "Holder Risk", weight: 10, summary: "Non-exchange top-10 concentration and 24h churn." },
    { id: "cross_pool_spread", label: "Cross-Pool Spread", weight: 5, summary: "Cross-pool dispersion in bps with glitch filter." },
  ];
  const runs = (methodology?.uptime_history ?? []).slice(0, 3);

  return (
    <main className="workspace methodology-compact">
      <Link className="back-link" href="/">
        <ArrowLeft size={15} aria-hidden="true" /> Overview
      </Link>
      <header className="page-heading">
        <div>
          <p className="page-kicker">Scoring &amp; data credits</p>
          <h1>How the monitor works</h1>
          <p className="page-description">
            CoinGecko-only six-pillar institutional stablecoin risk model, aligned with Gauntlet and Chaos Labs lending frameworks.
          </p>
        </div>
        <span className="version-pill">Methodology v2.0</span>
      </header>

      <section className="method-steps-grid" aria-label="3-step summary">
        {PILLAR_STEPS.map((item) => (
          <article className="panel method-step-card" key={item.step}>
            <span className="method-step-kicker">Step {item.step}</span>
            <h3>{item.title}</h3>
            <p>{item.body}</p>
          </article>
        ))}
      </section>

      <section className="section-block" aria-labelledby="compact-signals-heading">
        <div className="section-heading">
          <div>
            <h2 id="compact-signals-heading">Six Pillars &amp; Weights</h2>
            <p>Normal 90–100 · Watch 75–89 · Warning 50–74 · Critical &lt; 50 · Unknown (stale &gt; 60m or missing price)</p>
          </div>
        </div>
        <div className="panel compact-signal-list">
          {pillars.map((pillar) => (
            <div className="compact-signal-row" key={pillar.id}>
              <span className="compact-signal-name">{pillar.label}</span>
              <span className="signal-weight-pill tabular-nums">{pillar.weight}%</span>
              <span className="compact-signal-desc">{pillar.summary}</span>
            </div>
          ))}
        </div>
      </section>

      <section className="section-block" aria-labelledby="bands-heading">
        <div className="section-heading">
          <div>
            <h2 id="bands-heading">LTV / LT / Supply-Cap Bands</h2>
            <p>Guardrails scale with the composite health score.</p>
          </div>
        </div>
        <div className="panel table-panel">
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Band</th>
                  <th scope="col">Score</th>
                  <th scope="col">Max LTV</th>
                  <th scope="col">Liquidation threshold</th>
                  <th scope="col">Supply cap</th>
                </tr>
              </thead>
              <tbody>
                {BANDS.map((band) => (
                  <tr key={band.tier}>
                    <th scope="row">{band.tier}</th>
                    <td className="tabular-nums">{band.score}</td>
                    <td className="tabular-nums">{band.ltv}</td>
                    <td className="tabular-nums">{band.lt}</td>
                    <td className="tabular-nums">{band.cap}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section className="section-block" aria-labelledby="compact-runs-heading">
        <div className="section-heading">
          <div>
            <h2 id="compact-runs-heading">Recent Collector Status</h2>
          </div>
          <span className="section-side-note">Latest {runs.length} runs</span>
        </div>
        <div className="panel table-panel">
          {runs.length === 0 ? (
            <div className="empty-state">
              <p>Collector run history is unavailable.</p>
            </div>
          ) : (
            <div className="table-scroll">
              <table className="data-table run-table-compact">
                <thead>
                  <tr>
                    <th scope="col">Time UTC</th>
                    <th scope="col">Status</th>
                    <th scope="col">Assets</th>
                    <th scope="col">Summary</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((run) => (
                    <tr key={run.id}>
                      <td className="tabular-nums">{formatDateTime(run.completed_at ?? run.started_at)}</td>
                      <td>
                        <span className={`run-status run-${run.status}`}>{run.status}</span>
                      </td>
                      <td className="tabular-nums">{run.assets_processed}</td>
                      <td className="run-summary-cell" title={run.error_summary ?? undefined}>
                        {summarizeRunNote(run)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>

      <p className="attribution-line">
        Data by CoinGecko API <span>·</span> Gauntlet / Chaos Labs–aligned six-pillar model · Read-only decision-support, not smart-contract auditing, insurance, or custody.
      </p>
    </main>
  );
}
