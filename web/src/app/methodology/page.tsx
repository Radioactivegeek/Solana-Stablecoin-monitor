import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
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
  { tier: "Normal", variant: "normal" as const, score: "90–100", ltv: "90%", lt: "95%", cap: "10× depth" },
  { tier: "Watch", variant: "watch" as const, score: "75–89", ltv: "80%", lt: "90%", cap: "5× depth" },
  { tier: "Warning", variant: "warning" as const, score: "50–74", ltv: "60%", lt: "80%", cap: "2× depth" },
  { tier: "Critical", variant: "critical" as const, score: "< 50", ltv: "30%", lt: "60%", cap: "$0.00" },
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
        <Badge variant="outline" className="font-mono text-xs px-3 py-1">Methodology v2.0</Badge>
      </header>

      <section className="method-steps-grid" aria-label="3-step summary">
        {PILLAR_STEPS.map((item) => (
          <Card className="method-step-card" key={item.step}>
            <span className="method-step-kicker">Step {item.step}</span>
            <h3>{item.title}</h3>
            <p>{item.body}</p>
          </Card>
        ))}
      </section>

      <section className="section-block" aria-labelledby="compact-signals-heading">
        <div className="section-heading">
          <div>
            <h2 id="compact-signals-heading">Six Pillars &amp; Weights</h2>
            <p>Normal 90–100 · Watch 75–89 · Warning 50–74 · Critical &lt; 50 · Unknown (stale &gt; 60m or missing price)</p>
          </div>
        </div>
        <Card className="compact-signal-list overflow-hidden">
          {pillars.map((pillar) => (
            <div className="compact-signal-row" key={pillar.id}>
              <span className="compact-signal-name">{pillar.label}</span>
              <Badge variant="secondary" className="font-mono tabular-nums text-highlight w-fit">{pillar.weight}%</Badge>
              <span className="compact-signal-desc">{pillar.summary}</span>
            </div>
          ))}
        </Card>
      </section>

      <section className="section-block" aria-labelledby="bands-heading">
        <div className="section-heading">
          <div>
            <h2 id="bands-heading">LTV / LT / Supply-Cap Bands</h2>
            <p>Guardrails scale with the composite health score.</p>
          </div>
        </div>
        <Card className="overflow-hidden">
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead>Band</TableHead>
                  <TableHead>Score</TableHead>
                  <TableHead>Max LTV</TableHead>
                  <TableHead>Liquidation threshold</TableHead>
                  <TableHead>Supply cap</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {BANDS.map((band) => (
                  <TableRow key={band.tier}>
                    <TableCell><Badge variant={band.variant}>{band.tier}</Badge></TableCell>
                    <TableCell className="font-mono tabular-nums">{band.score}</TableCell>
                    <TableCell className="font-mono tabular-nums">{band.ltv}</TableCell>
                    <TableCell className="font-mono tabular-nums">{band.lt}</TableCell>
                    <TableCell className="font-mono tabular-nums">{band.cap}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </section>

      <section className="section-block" aria-labelledby="compact-runs-heading">
        <div className="section-heading">
          <div>
            <h2 id="compact-runs-heading">Recent Collector Status</h2>
          </div>
          <span className="section-side-note font-mono">Latest {runs.length} runs</span>
        </div>
        <Card className="overflow-hidden">
          {runs.length === 0 ? (
            <div className="empty-state">
              <p>Collector run history is unavailable.</p>
            </div>
          ) : (
            <CardContent className="p-0">
              <Table className="run-table-compact">
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Time UTC</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Assets</TableHead>
                    <TableHead>Summary</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {runs.map((run) => (
                    <TableRow key={run.id}>
                      <TableCell className="font-mono tabular-nums">{formatDateTime(run.completed_at ?? run.started_at)}</TableCell>
                      <TableCell>
                        <Badge
                          variant={
                            run.status === "succeeded"
                              ? "normal"
                              : run.status === "partial"
                                ? "watch"
                                : "critical"
                          }
                          className="capitalize"
                        >
                          {run.status}
                        </Badge>
                      </TableCell>
                      <TableCell className="font-mono tabular-nums">{run.assets_processed}</TableCell>
                      <TableCell className="run-summary-cell" title={run.error_summary ?? undefined}>
                        {summarizeRunNote(run)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          )}
        </Card>
      </section>

      <p className="attribution-line">
        Data by CoinGecko API <span>·</span> Gauntlet / Chaos Labs–aligned six-pillar model · Read-only decision-support, not smart-contract auditing, insurance, or custody.
      </p>
    </main>
  );
}
