import type { Metadata } from "next";
import { getMethodologyData } from "@/lib/data";
import { formatDateTime } from "@/lib/format";
import { StatusBadge } from "@/components/StatusBadge";

export const dynamic = "force-dynamic";

export const metadata: Metadata = { title: "Methodology & data credits" };

function summarizeRunNote(run: { assets_processed: number; error_summary?: string | null }): string {
  const raw = run.error_summary?.trim();
  if (!raw) {
    return `${run.assets_processed} assets scored · no issues`;
  }

  const parts: string[] = [];

  const assetsMatch = raw.match(/(\d+\s*\/\s*\d+)\s*assets?(?:\s+scored)?/i);
  if (assetsMatch) {
    parts.push(`${assetsMatch[1].replace(/\s+/g, "")} assets scored`);
  } else if (run.assets_processed > 0) {
    parts.push(`${run.assets_processed} assets`);
  }

  const vaultsMatch = raw.match(/(\d+\s*\/\s*\d+)\s*(?:eligible\s+)?(?:pool\s+)?vaults?(?:\s+resolved)?/i);
  if (vaultsMatch) {
    parts.push(`${vaultsMatch[1].replace(/\s+/g, "")} vaults resolved`);
  }

  if (/pyth.*(?:unconfigured|not configured|unavailable|disabled|skipped)/i.test(raw)) {
    parts.push("Pyth unconfigured");
  } else if (/pyth.*(?:stale|timeout|error|failed)/i.test(raw)) {
    parts.push("Pyth degraded");
  }

  if (/coingecko.*(?:rate|429|limit|timeout|error|failed)/i.test(raw)) {
    parts.push("CoinGecko partial");
  }

  if (/helius.*(?:timeout|error|failed|unconfigured)/i.test(raw)) {
    parts.push("Helius degraded");
  }

  if (parts.length > 0) {
    return parts.join(" · ");
  }

  const singleLine = raw.replace(/\s+/g, " ");
  return singleLine.length > 88 ? `${singleLine.slice(0, 85)}…` : singleLine;
}

export default async function MethodologyPage() {
  let methodology: Awaited<ReturnType<typeof getMethodologyData>> | null = null;
  try {
    methodology = await getMethodologyData();
  } catch {
    methodology = null;
  }

  const weights = methodology?.weights ?? {
    price_deviation: 35,
    pool_skew: 25,
    liquidity_drop: 15,
    oracle_health: 15,
    holder_concentration: 10,
  };

  const freshnessPolicy = methodology?.dashboard_freshness ?? {
    fresh_through_minutes: 20,
    delayed_through_minutes: 60,
    delayed_label: "Delayed (cron jitter)",
    stale_after_minutes: 60,
    stale_behavior: "Force displayed status to Unknown and score to null.",
  };

  const runs = (methodology?.uptime_history ?? []).slice(0, 5);

  const steps = [
    {
      step: "Step 1",
      title: "Collect Live Solana Data",
      body: "Every ~15 minutes, we check DEX prices, stable-pool vault balances, liquidity depth, and top holder concentration across 7 Solana stablecoins.",
    },
    {
      step: "Step 2",
      title: "Score 5 Health Signals (0–100)",
      body: "Each stablecoin gets a simple 0–100 Peg-Health Score. If a data source (like Pyth oracle) is unavailable, we re-balance the remaining weights rather than guessing or faking a zero.",
    },
    {
      step: "Step 3",
      title: "Flag Stress & Guardrails",
      body: "If risk stays elevated for 2 consecutive checks, we trigger an alert and highlight practical parameter guardrails (like tightening borrow caps or LTVs) for lending protocols and issuers.",
    },
  ];

  const scoreTiers: Array<{
    status: "Normal" | "Watch" | "Warning" | "Critical" | "Unknown";
    range: string;
    description: string;
  }> = [
    {
      status: "Normal",
      range: "90–100",
      description: "Trading tightly near $1.00 with healthy pool balance.",
    },
    {
      status: "Watch",
      range: "75–89",
      description: "Early drift or pool imbalance; monitor closely.",
    },
    {
      status: "Warning",
      range: "50–74",
      description: "Clear peg or liquidity stress; consider tighter protocol limits.",
    },
    {
      status: "Critical",
      range: "< 50",
      description: "Severe depeg or liquidity drain underway.",
    },
    {
      status: "Unknown",
      range: "—",
      description: `Required price or pool reserve data is missing or stale (> ${freshnessPolicy.stale_after_minutes} min old). We never label missing data as Normal.`,
    },
  ];

  const signals = [
    {
      name: "Price Deviation",
      weight: weights.price_deviation,
      what: "Checks how far the Solana DEX price has drifted from $1.00.",
      why: "Even a 0.30%–0.75% slip can signal redemption pressure before a full depeg hits.",
      optionalNote: null,
    },
    {
      name: "Pool Skew",
      weight: weights.pool_skew,
      what: "Checks if verified stable-to-stable liquidity pools (over $100k) are becoming one-sided.",
      why: "When traders dump a stablecoin, pools fill up with that token before the headline price collapses.",
      optionalNote: null,
    },
    {
      name: "Liquidity Drop",
      weight: weights.liquidity_drop,
      what: "Tracks 24-hour drops in pool reserves.",
      why: "Shrinking liquidity means liquidators cannot exit collateral cleanly during market stress.",
      optionalNote: null,
    },
    {
      name: "Oracle Health",
      weight: weights.oracle_health,
      what: "Compares Pyth oracle feeds against live DEX prices and checks feed freshness.",
      why: "Stale or lagging oracles let attackers borrow against overpriced collateral.",
      optionalNote: "Optional — shown as Unavailable when Pyth is not configured.",
    },
    {
      name: "Holder Concentration",
      weight: weights.holder_concentration,
      what: "Watches sudden jumps in the share held by the top 10 wallets alongside active mint/freeze authorities.",
      why: "Flags large-holder exit or custody risks before they hit secondary markets.",
      optionalNote: null,
    },
  ];

  const guardrails = [
    {
      name: "Oracle-Lag Risk",
      summary: "DEX price slips while oracle lags → Use min(DEX, Oracle) pricing or pause new borrows.",
    },
    {
      name: "Thin Exit Liquidity",
      summary: "Reserves drop or pools turn one-sided → Lower max LTV or tighten supply caps.",
    },
    {
      name: "Canary-Pool Drain",
      summary: "Small secondary pools skew first → Put asset on active risk watch.",
    },
    {
      name: "Concentration / Authority Risk",
      summary: "Top-10 holder share spikes → Review vault isolation and counterparty limits.",
    },
  ];

  const antiNoiseRules = [
    {
      title: "2-Check Confirmation",
      detail: "Requires 2 consecutive Warning or Critical readings before firing a Telegram/Discord alert.",
    },
    {
      title: "60-Minute Cooldown",
      detail: "Prevents alert spam unless severity escalates from Warning to Critical.",
    },
    {
      title: "Recovery Buffer",
      detail: "Requires sustained improvement before downgrading an active warning.",
    },
  ];

  return (
    <main className="workspace methodology-page">
      <header className="page-heading">
        <div>
          <p className="page-kicker">Plain-English Guide &amp; Data Credits</p>
          <h1>How the monitor works</h1>
          <p className="page-description">
            A plain-English guide to how we track Solana stablecoin health, flag depeg risks early, and keep alerts reliable.
          </p>
        </div>
        <span className="version-pill">Methodology v1.1</span>
      </header>

      {!methodology ? (
        <div className="inline-notice" role="status">
          Live collector run history is temporarily unavailable. The documented scoring guide remains active below.
        </div>
      ) : null}

      <section aria-labelledby="steps-heading">
        <div className="section-heading">
          <div>
            <h2 id="steps-heading">How It Works in 3 Steps</h2>
            <p>Higher Peg-Health Scores mean healthier observed market conditions.</p>
          </div>
        </div>
        <div className="method-steps-grid">
          {steps.map((item) => (
            <article className="panel method-step-card" key={item.step}>
              <span className="method-step-kicker">{item.step}</span>
              <h3>{item.title}</h3>
              <p>{item.body}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="section-block" aria-labelledby="tiers-heading">
        <div className="section-heading">
          <div>
            <h2 id="tiers-heading">Score Tiers &amp; Data Freshness</h2>
            <p>What each status badge means and how snapshot age affects what you see.</p>
          </div>
        </div>
        <div className="panel tiers-panel">
          <div className="tier-list">
            {scoreTiers.map((tier) => (
              <div className="tier-row" key={tier.status}>
                <div className="tier-badge-col">
                  <StatusBadge status={tier.status} />
                </div>
                <span className="tier-range tabular-nums">{tier.range}</span>
                <p className="tier-desc">{tier.description}</p>
              </div>
            ))}
          </div>
          <p className="freshness-strip">
            <strong>Data freshness:</strong>{" "}
            <span>Fresh (≤ {freshnessPolicy.fresh_through_minutes} min)</span>
            <span aria-hidden="true"> · </span>
            <span>Delayed ({freshnessPolicy.fresh_through_minutes + 1}–{freshnessPolicy.delayed_through_minutes} min)</span>
            <span aria-hidden="true"> · </span>
            <span>Stale (&gt; {freshnessPolicy.stale_after_minutes} min — displayed as Unknown)</span>
          </p>
        </div>
      </section>

      <section className="section-block" aria-labelledby="signals-heading">
        <div className="section-heading">
          <div>
            <h2 id="signals-heading">The 5 Signals Explained Simply</h2>
            <p>Each stablecoin&apos;s 0–100 score combines five weighted checks across Solana markets and on-chain reserves.</p>
          </div>
        </div>
        <div className="signals-explain-grid">
          {signals.map((signal) => (
            <article className="panel signal-explain-card" key={signal.name}>
              <div className="signal-explain-top">
                <h3>{signal.name}</h3>
                <span className="signal-weight-pill tabular-nums">{signal.weight}% weight</span>
              </div>
              <p className="signal-explain-line">
                <strong>What it checks:</strong> {signal.what}
              </p>
              <p className="signal-explain-line">
                <strong>Why it matters:</strong> {signal.why}
              </p>
              {signal.optionalNote ? <p className="signal-optional-note">{signal.optionalNote}</p> : null}
            </article>
          ))}
        </div>
      </section>

      <section className="section-block" aria-labelledby="guardrails-heading">
        <div className="section-heading">
          <div>
            <h2 id="guardrails-heading">Protocol Guardrails &amp; Anti-Noise Rules</h2>
            <p>Actionable risk patterns for lending protocols alongside safeguards that filter out one-off blips.</p>
          </div>
        </div>
        <div className="guardrails-split-grid">
          <div className="panel guardrail-summary-panel">
            <h3>4 Depeg Patterns &amp; Guardrails</h3>
            <ul className="guardrail-bullet-list">
              {guardrails.map((item) => (
                <li key={item.name}>
                  <strong>{item.name}:</strong> <span>{item.summary}</span>
                </li>
              ))}
            </ul>
          </div>
          <div className="panel anti-noise-summary-panel">
            <h3>How We Avoid False Alarms</h3>
            <ul className="anti-noise-bullet-list">
              {antiNoiseRules.map((rule) => (
                <li key={rule.title}>
                  <strong>{rule.title}:</strong> <span>{rule.detail}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      <section className="section-block" aria-labelledby="uptime-heading">
        <div className="section-heading">
          <div>
            <h2 id="uptime-heading">Recent Collector Runs</h2>
            <p>Latest automated collection cycles (most recent 5 runs).</p>
          </div>
          <span className="section-side-note">Last {runs.length} runs</span>
        </div>
        <div className="panel table-panel">
          {runs.length === 0 ? (
            <div className="empty-state">
              <p>No collector run history is available.</p>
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
                  {runs.map((run) => {
                    const summary = summarizeRunNote(run);
                    return (
                      <tr key={run.id}>
                        <td className="tabular-nums">{formatDateTime(run.completed_at ?? run.started_at)}</td>
                        <td>
                          <span className={`run-status run-${run.status}`}>{run.status}</span>
                        </td>
                        <td className="tabular-nums">{run.assets_processed}</td>
                        <td className="run-summary-cell" title={run.error_summary ?? undefined}>
                          {summary}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>

      <section className="section-block" aria-labelledby="tech-details-heading">
        <details className="panel method-details">
          <summary id="tech-details-heading">Technical details: exact score thresholds &amp; formula</summary>
          <div className="method-details-body">
            <div className="formula-block">
              PegHealth = round( Σ(weightᵢ × healthᵢ) / Σ(weightᵢ), 1 )
              <small>
                Summed only over fresh, available signals. Price deviation and eligible stable-pool skew are required; missing optional signals are renormalized out.
              </small>
            </div>

            <div className="table-scroll">
              <table className="data-table thresholds-table">
                <thead>
                  <tr>
                    <th scope="col">Signal</th>
                    <th scope="col">Watch</th>
                    <th scope="col">Warning</th>
                    <th scope="col">Critical</th>
                    <th scope="col">Notes</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <th scope="row">Price deviation</th>
                    <td>≥ 0.30%</td>
                    <td>≥ 0.75%</td>
                    <td>≥ 1.50%</td>
                    <td>Only a ≥ 1.50% deviation can unilaterally force Critical.</td>
                  </tr>
                  <tr>
                    <th scope="row">Pool skew</th>
                    <td>z ≥ 2.0</td>
                    <td>z ≥ 3.0 or dominance ≥ 75%</td>
                    <td>z ≥ 4.0 or dominance ≥ 85%</td>
                    <td>Verified stable-to-stable pools ≥ $100k; canaries excluded from top-level overrides.</td>
                  </tr>
                  <tr>
                    <th scope="row">Liquidity drop</th>
                    <td>≤ −20%</td>
                    <td>≤ −35%</td>
                    <td>≤ −50%</td>
                    <td>Comparable 24-hour reserve evidence required.</td>
                  </tr>
                  <tr>
                    <th scope="row">Oracle health</th>
                    <td>Age ≥ 2× heartbeat or spread ≥ 0.25%</td>
                    <td>Spread ≥ 0.50%</td>
                    <td>Confirmed fresh spread ≥ 1.00%</td>
                    <td>Only fresh confirmed DEX/Pyth spread can unilaterally force Critical.</td>
                  </tr>
                  <tr>
                    <th scope="row">Holder concentration</th>
                    <td>Positive delta (informational)</td>
                    <td>≥ +5.0 pts</td>
                    <td>≥ +10.0 pts</td>
                    <td>Requires current and comparable prior top-10 observations.</td>
                  </tr>
                </tbody>
              </table>
            </div>

            {methodology?.calibration_note ? (
              <p className="calibration-source">{methodology.calibration_note}</p>
            ) : null}
          </div>
        </details>
      </section>

      <section className="section-block" aria-labelledby="credits-heading">
        <div className="section-heading">
          <div>
            <h2 id="credits-heading">Data sources &amp; disclaimer</h2>
            <p>Read-only market and on-chain inputs powering the monitor.</p>
          </div>
        </div>
        <div className="source-list">
          <article className="panel source-item">
            <span className="source-number">01</span>
            <div>
              <h3>CoinGecko Onchain API</h3>
              <p>Primary market and pool data: token prices, metadata, supported pool observations, and liquidity context.</p>
              <a href="https://www.coingecko.com/en/api" target="_blank" rel="noreferrer">
                Data by CoinGecko API <span aria-hidden="true">↗</span>
              </a>
            </div>
          </article>
          <article className="panel source-item">
            <span className="source-number">02</span>
            <div>
              <h3>Pyth Hermes REST</h3>
              <p>Optional supporting oracle price, confidence interval, and publish-time checks when configured.</p>
            </div>
          </article>
          <article className="panel source-item">
            <span className="source-number">03</span>
            <div>
              <h3>Helius Solana RPC</h3>
              <p>Read-only on-chain reserve verification, top holder share, and mint/freeze authority checks. No wallet connection or signing.</p>
            </div>
          </article>
        </div>
        <div className="limits-callout">
          <StatusBadge status="Unknown" />
          <p>
            Informational decision-support tool only—not smart-contract auditing, insurance, or custody.
          </p>
        </div>
      </section>

      <p className="attribution-line">
        Data by CoinGecko API <span>·</span> Supporting sources: Pyth Hermes and Helius Solana RPC.
      </p>
    </main>
  );
}
