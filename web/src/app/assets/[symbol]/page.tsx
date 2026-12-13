import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ArrowLeft, ArrowUpRight, CircleHelp, Database, ExternalLink, ShieldCheck } from "lucide-react";
import { AssetVisuals } from "@/components/AssetVisuals";
import { CopyAddress } from "@/components/CopyAddress";
import { PriceCharts } from "@/components/PriceCharts";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { getAssetData, type HealthStatus, type JsonRecord } from "@/lib/data";
import { formatCompactUsd, formatPercent, formatPrice, formatUsd, humanizeSignalName } from "@/lib/format";

export const dynamic = "force-dynamic";

const signalNames = [
  "peg_stability",
  "exit_depth",
  "liquidity_health",
  "sell_pressure",
  "holder_risk",
  "cross_pool_spread",
] as const;

const PILLAR_WEIGHTS: Record<string, number> = {
  peg_stability: 25,
  exit_depth: 25,
  liquidity_health: 20,
  sell_pressure: 15,
  holder_risk: 10,
  cross_pool_spread: 5,
};

function record(value: unknown): JsonRecord | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? value as JsonRecord
    : null;
}

function numberValue(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function formatPillarSummary(pillarId: string, raw: JsonRecord | null): string {
  if (!raw) return "Observation unavailable";
  const fixed = (value: unknown, digits = 2) => {
    const parsed = numberValue(value);
    return parsed === null ? "—" : parsed.toFixed(digits);
  };
  const price = (value: unknown) => {
    const parsed = numberValue(value);
    return parsed === null ? "—" : formatPrice(parsed);
  };
  const compact = (value: unknown) => formatCompactUsd(numberValue(value));

  switch (pillarId) {
    case "peg_stability": {
      const persistence = numberValue(raw.persistence_1h);
      return [
        `Trading ${fixed(raw.peg_dev_bps)} bps from $1.00 (${price(raw.dex_price_usd)})`,
        `${persistence === null ? "—" : (persistence * 100).toFixed(0)}% of last 1h off-peg · 30m low ${price(raw.lowest_low_30m)}`,
      ].join("\n");
    }
    case "exit_depth":
      return [
        `${compact(raw.exit_depth_2pct_usd)} executable within 2% slippage`,
        `$10M exit impact: ${fixed(raw.slippage_10m_pct)}% · ${fixed(raw.active_pool_count, 0)} verified pools`,
      ].join("\n");
    case "liquidity_health":
      return [
        `24h volume/liquidity turnover: ${fixed(raw.vol_to_liq_ratio)}x`,
        `5m volume: ${fixed(raw.volume_surge_5m)}x rolling average`,
      ].join("\n");
    case "sell_pressure": {
      const ratio = numberValue(raw.sell_pressure_ratio);
      return [
        `5m sell share: ${ratio === null ? "—" : (ratio * 100).toFixed(1)}% (${fixed(raw.sells_m5, 0)} sells / ${fixed(raw.buys_m5, 0)} buys)`,
        raw.coordinated_sell === true ? "Coordinated sell surge detected" : "Balanced order flow",
      ].join("\n");
    }
    case "holder_risk":
      return [
        `Non-exchange top-10 share: ${fixed(raw.non_exchange_top10_pct)}%`,
        `Exchange/protocol share: ${fixed(raw.exchange_share_pct)}% · 24h churn ${fixed(raw.holder_churn_24h_pct)}%`,
      ].join("\n");
    case "cross_pool_spread":
      return [
        `Cross-pool dispersion: ${fixed(raw.dispersion_bps)} bps`,
        raw.single_pool_glitch === true ? "Single-venue outlier filtered" : "Venues trading in alignment",
      ].join("\n");
    default:
      return "Observation unavailable";
  }
}

function AuthorityBadge({ label, value }: { label: string; value: boolean | null }) {
  const variant = value === null ? "unknown" : value ? "warning" : "normal";
  const text = value === null ? "Unknown" : value ? "Active" : "Inactive";
  return (
    <Badge variant={variant} className="font-mono text-[11px]">
      {label}: {text}
    </Badge>
  );
}

function tierBadgeVariant(tier: string): "normal" | "watch" | "warning" | "critical" {
  const lowered = tier.toLowerCase();
  if (lowered === "normal") return "normal";
  if (lowered === "watch") return "watch";
  if (lowered === "critical") return "critical";
  return "warning";
}

function getSignal(data: JsonRecord | null, name: string): JsonRecord | null {
  return record(data?.[name]);
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ symbol: string }>;
}): Promise<Metadata> {
  const { symbol } = await params;
  return { title: `${symbol.toUpperCase()} asset detail` };
}

export default async function AssetDetailPage({
  params,
}: {
  params: Promise<{ symbol: string }>;
}) {
  const { symbol } = await params;
  const data = await getAssetData(symbol);
  if (!data) notFound();

  const { asset, snapshot } = data;
  const signalContainer = data.snapshot_freshness !== "stale"
    ? record(snapshot?.signal_scores_json.signals)
    : null;
  const healthScore = snapshot?.peg_health_score ?? null;
  const currentStatus: HealthStatus = snapshot?.status ?? "Unknown";
  const price = snapshot?.dex_price_usd ?? null;
  const priceDeviation = price === null ? null : (price - 1) * 100;
  const availableCount = signalNames.filter((name) => getSignal(signalContainer, name)?.available === true).length;
  const breachedCount = data.snapshot_freshness !== "stale"
    && typeof snapshot?.signal_scores_json.breached_signal_count === "number"
    ? snapshot.signal_scores_json.breached_signal_count
    : null;
  const holderShare = data.holder_snapshot?.top10_share_pct ?? snapshot?.top10_holder_share_pct ?? null;
  const guidance = data.snapshot_freshness !== "stale"
    ? record(snapshot?.signal_scores_json.protocol_risk_guidance)
    : null;
  const parameters = data.snapshot_freshness !== "stale"
    ? record(snapshot?.signal_scores_json.protocol_parameters)
    : null;
  const exitDepthRaw = record(getSignal(signalContainer, "exit_depth")?.raw);
  const pegRaw = record(getSignal(signalContainer, "peg_stability")?.raw);
  const sellRaw = record(getSignal(signalContainer, "sell_pressure")?.raw);
  const holderRaw = record(getSignal(signalContainer, "holder_risk")?.raw);
  const liquidityRaw = record(getSignal(signalContainer, "liquidity_health")?.raw);
  const volume24hUsd = numberValue(liquidityRaw?.volume_24h_usd);
  const breachedPillars = signalNames
    .map((name) => ({ name, tier: getSignal(signalContainer, name)?.tier }))
    .filter((pillar) => typeof pillar.tier === "string"
      && ["Watch", "Warning", "Critical"].includes(pillar.tier as string));
  const mintLink = asset.mint_address
    ? `https://solscan.io/token/${encodeURIComponent(asset.mint_address)}`
    : null;

  return (
    <main className="workspace">
      <div className="breadcrumb-row">
        <Link className="back-link" href="/"><ArrowLeft size={15} aria-hidden="true" /> Overview</Link>
        <span className="breadcrumb-separator">/</span>
        <span>{asset.symbol}</span>
      </div>

      <header className="asset-detail-header">
        <div className="asset-detail-title">
          <div className="asset-heading-line">
            <h1>{asset.symbol}</h1>
            <StatusBadge status={currentStatus} />
          </div>
          <p>{asset.name} <span>·</span> {asset.decimals === null ? "Decimals unavailable" : `${asset.decimals} decimals`}</p>
        </div>
        <div className="detail-score-block">
          <span className="field-label">Peg-health score</span>
          <strong className="detail-score font-mono tabular-nums">{healthScore === null ? "—" : healthScore.toFixed(1)}<small>{healthScore === null ? "" : " / 100"}</small></strong>
          <span>{availableCount}/6 pillars available</span>
        </div>
      </header>

      <Card className="mt-4 overflow-hidden">
        <div className="grid grid-cols-1 sm:grid-cols-3 divide-y sm:divide-y-0 sm:divide-x divide-border">
          <div className="p-4 min-w-0">
            <span className="field-label">DEX price vs $1.00</span>
            <strong className="mt-1.5 block font-mono tabular-nums text-base font-medium truncate">{formatPrice(price)}</strong>
            <small className="mt-1 block font-mono text-[11px] text-muted-foreground">
              {priceDeviation === null ? "Deviation unavailable" : `${priceDeviation > 0 ? "+" : ""}${(priceDeviation * 100).toFixed(2)} bps from peg`}
            </small>
          </div>
          <div className="p-4 min-w-0">
            <span className="field-label">2% exit depth</span>
            <strong className="mt-1.5 block font-mono tabular-nums text-base font-medium truncate">
              {formatCompactUsd(numberValue(exitDepthRaw?.exit_depth_2pct_usd))}
            </strong>
            <small className="mt-1 block font-mono text-[11px] text-muted-foreground">
              24h vol {formatCompactUsd(volume24hUsd)}
            </small>
          </div>
          <div className="p-4 min-w-0">
            <span className="field-label">Tracked liquidity</span>
            <strong className="mt-1.5 block font-mono tabular-nums text-base font-medium truncate">
              {formatCompactUsd(snapshot?.total_liquidity_usd ?? null)}
            </strong>
            <small className="mt-1 block font-mono text-[11px] text-muted-foreground">
              24h change {formatPercent(snapshot?.liquidity_24h_change_pct ?? null)}
            </small>
          </div>
        </div>
      </Card>

      <section className="section-block" aria-labelledby="guardrail-card-heading">
        <div className="section-heading">
          <div>
            <h2 id="guardrail-card-heading">Protocol Parameter Guardrail</h2>
            <p>Deterministic Gauntlet / Chaos Labs–aligned recommendations from the current pillar evidence.</p>
          </div>
          <Badge variant="outline" className="font-mono text-[11px]">
            {typeof parameters?.guardrail_action === "string" ? parameters.guardrail_action : "Evidence unavailable"}
          </Badge>
        </div>
        <Card className="protocol-parameter-card">
          <div className="parameter-grid">
            <div>
              <span className="field-label">Suggested Max LTV</span>
              <strong className="font-mono tabular-nums">
                {numberValue(parameters?.suggested_max_ltv_pct) === null
                  ? "Pause"
                  : `${numberValue(parameters?.suggested_max_ltv_pct)}%`}
              </strong>
              <small>By risk-tier band</small>
            </div>
            <div>
              <span className="field-label">Liquidation Threshold</span>
              <strong className="font-mono tabular-nums">
                {numberValue(parameters?.suggested_liquidation_threshold_pct) === null
                  ? "—"
                  : `${numberValue(parameters?.suggested_liquidation_threshold_pct)}%`}
              </strong>
              <small>Suggested threshold</small>
            </div>
            <div>
              <span className="field-label">Safe Supply Cap</span>
              <strong className="font-mono tabular-nums">{formatCompactUsd(numberValue(parameters?.recommended_supply_cap_usd))}</strong>
              <small>Depth-scaled by band</small>
            </div>
            <div>
              <span className="field-label">1h Peg Persistence</span>
              <strong className="font-mono tabular-nums">
                {numberValue(pegRaw?.persistence_1h) === null
                  ? "—"
                  : `${(numberValue(pegRaw?.persistence_1h)! * 100).toFixed(0)}%`}
              </strong>
              <small>Share of 1h candles &gt;50 bps off peg</small>
            </div>
          </div>
          <p className="parameter-vector">
            {typeof parameters?.economic_vector === "string"
              ? parameters.economic_vector
              : "Parameter guidance is unavailable because required price or liquidity evidence is missing or stale."}
          </p>
        </Card>
      </section>

      <Card className="mint-panel mt-3">
        <div className="mint-identity">
          <span className="field-label">Verified mint address</span>
          {asset.mint_address ? (
            <div className="mint-address-row">
              <code title={asset.mint_address}>{asset.mint_address}</code>
              <CopyAddress value={asset.mint_address} />
              {mintLink ? (
                <Button variant="outline" size="sm" asChild>
                  <a href={mintLink} target="_blank" rel="noreferrer" className="text-[#60A5FA] hover:text-[#93C5FD]">
                    Solscan <ExternalLink size={12} aria-hidden="true" />
                  </a>
                </Button>
              ) : null}
            </div>
          ) : <strong className="missing-text">Mint address unavailable</strong>}
        </div>
        <div className="authority-group" aria-label="Mint authorities">
          <AuthorityBadge label="Mint authority" value={asset.mint_authority_active} />
          <AuthorityBadge label="Freeze authority" value={asset.freeze_authority_active} />
        </div>
      </Card>

      <section className="section-block" aria-labelledby="signals-heading">
        <div className="section-heading">
          <div>
            <h2 id="signals-heading">Six institutional pillars</h2>
            <p>Measured inputs, pillar sub-scores, and normalized weights (25% / 25% / 20% / 15% / 10% / 5%).</p>
          </div>
          <span className="section-side-note font-mono">
            {availableCount} available · {breachedCount === null ? "—" : breachedCount} breached
          </span>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {signalNames.map((name) => {
            const signal = getSignal(signalContainer, name);
            const available = signal?.available === true;
            const score = numberValue(signal?.score);
            const weight = numberValue(signal?.effective_weight_pct);
            const tier = typeof signal?.tier === "string" ? signal.tier : null;
            return (
              <Card className={`p-4 gap-3 ${!available ? "opacity-80" : ""}`} key={name}>
                <div className="flex items-start justify-between gap-2">
                  <h3 className="text-sm font-semibold">{humanizeSignalName(name)}</h3>
                  {available && tier ? (
                    <Badge variant={tierBadgeVariant(tier)}>{tier}</Badge>
                  ) : (
                    <CircleHelp size={16} className="text-muted-foreground" aria-label="Unavailable signal" />
                  )}
                </div>
                <p className="min-h-[38px] whitespace-pre-line font-mono text-[11px] leading-relaxed text-[#9BA4B0]">
                  {available
                    ? formatPillarSummary(name, record(signal?.raw))
                    : data.snapshot_freshness === "stale"
                      ? "Unavailable (stale snapshot)"
                      : "Unavailable (renormalized)"}
                </p>
                <div className="grid grid-cols-3 gap-2 border-t border-border pt-2.5">
                  <div>
                    <span className="field-label">Sub-score</span>
                    <strong className="mt-1 block font-mono tabular-nums text-xs">{score === null ? "—" : `${score.toFixed(1)}`}</strong>
                  </div>
                  <div>
                    <span className="field-label">Eff. weight</span>
                    <strong className="mt-1 block font-mono tabular-nums text-xs">{weight === null ? "—" : `${weight.toFixed(1)}%`}</strong>
                  </div>
                  <div>
                    <span className="field-label">Base</span>
                    <strong className="mt-1 block font-mono tabular-nums text-xs">{PILLAR_WEIGHTS[name]}%</strong>
                  </div>
                </div>
              </Card>
            );
          })}
        </div>
      </section>

      <section className="section-block" aria-labelledby="protocol-guardrails-heading">
        <div className="section-heading">
          <div>
            <h2 id="protocol-guardrails-heading">Protocol &amp; Issuer Risk Guardrails</h2>
            <p>Decision-support patterns for lending/borrowing risk and issuer operations; not smart-contract audit findings.</p>
          </div>
          <span className="section-side-note font-mono">
            {data.snapshot_freshness === "stale" ? "Stale evidence" : guidance ? "Recorded guidance" : "Unavailable"}
          </span>
        </div>
        <Card className="protocol-guardrails-panel">
          <p className="guardrail-summary">
            {typeof parameters?.economic_vector === "string"
              ? parameters.economic_vector
              : "Economic guardrail summary is unavailable because required price or liquidity evidence is missing or stale."}
          </p>
          {breachedPillars.length > 0 ? (
            <div className="guardrail-breach">
              <span className="field-label">Active breached pillars</span>
              <div className="guardrail-breach-list">
                {breachedPillars.map((pillar) => (
                  <Badge key={pillar.name} variant={tierBadgeVariant(String(pillar.tier))}>
                    {humanizeSignalName(pillar.name)} · {String(pillar.tier)}
                  </Badge>
                ))}
              </div>
            </div>
          ) : (
            <p className="guardrail-ok">
              All 6 institutional risk pillars are within normal operating tolerances.
            </p>
          )}
          <p className="protocol-guardrails-disclaimer">
            {typeof guidance?.disclaimer === "string"
              ? guidance.disclaimer
              : "Potential economic/logic failure patterns are decision-support only, not smart-contract audits, exploit findings, or guarantees of loss prevention."}
          </p>
        </Card>
      </section>

      <AssetVisuals
        slippage={[
          { label: "$1M", slippage_pct: numberValue(exitDepthRaw?.slippage_1m_pct) },
          { label: "$10M", slippage_pct: numberValue(exitDepthRaw?.slippage_10m_pct) },
          { label: "$50M", slippage_pct: numberValue(exitDepthRaw?.slippage_50m_pct) },
        ]}
        sellPressureRatio={numberValue(sellRaw?.sell_pressure_ratio)}
        nonExchangeTop10Pct={numberValue(holderRaw?.non_exchange_top10_pct)}
        exchangeSharePct={numberValue(holderRaw?.exchange_share_pct)}
      />

      <PriceCharts history={data.history} />

      <section className="section-block" aria-labelledby="pools-heading">
        <div className="section-heading">
          <div>
            <h2 id="pools-heading">Solana pools &amp; depth estimates</h2>
            <p>Latest tracked pool observations associated with this asset.</p>
          </div>
          <span className="section-side-note font-mono">{data.pools.length} pools</span>
        </div>
        <Card className="overflow-hidden">
          {data.pools.length === 0 ? (
            <div className="empty-state"><Database size={18} aria-hidden="true" /><p>No associated pool observations are available.</p></div>
          ) : (
            <CardContent className="p-0">
              <Table className="min-w-[880px]">
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Pool / DEX</TableHead>
                    <TableHead>Pair</TableHead>
                    <TableHead>Liquidity</TableHead>
                    <TableHead>Stable-pair dominance</TableHead>
                    <TableHead>Est. depth @ 1%</TableHead>
                    <TableHead>Est. depth @ 2%</TableHead>
                    <TableHead>Est. depth @ 5%</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.pools.map((pool) => (
                    <TableRow key={pool.pool_address}>
                      <TableCell>
                        <strong className="block text-foreground">{pool.dex_name ?? "DEX unavailable"}</strong>
                        <a className="pool-address" href={`https://solscan.io/account/${encodeURIComponent(pool.pool_address)}`} target="_blank" rel="noreferrer">
                          {pool.pool_address.slice(0, 5)}…{pool.pool_address.slice(-5)} <ArrowUpRight size={12} aria-hidden="true" />
                        </a>
                        {pool.is_canary_pool ? (
                          <div className="mt-1"><Badge variant="watch" className="text-[10px] px-1.5 py-0">Designated canary</Badge></div>
                        ) : null}
                        {pool.below_scoring_minimum ? (
                          <div className="mt-1"><Badge variant="outline" className="text-[10px] px-1.5 py-0 text-muted-foreground">Below $100k minimum</Badge></div>
                        ) : null}
                      </TableCell>
                      <TableCell className="font-mono tabular-nums">{pool.base_symbol ?? "—"} / {pool.quote_symbol ?? "—"}</TableCell>
                      <TableCell className="font-mono tabular-nums">{formatCompactUsd(pool.liquidity_usd)}</TableCell>
                      <TableCell className="font-mono tabular-nums">{formatPercent(pool.dominance_pct)}</TableCell>
                      {[1, 2, 5].map((impact) => {
                        const estimate = pool.impact_depth_estimates.find((depth) => depth.price_impact_pct === impact);
                        return <TableCell className="font-mono tabular-nums" key={impact}>{formatUsd(estimate?.estimated_depth_usd ?? null, 0)}</TableCell>;
                      })}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          )}
          <p className="estimate-footnote"><ShieldCheck size={14} aria-hidden="true" /> Depth values are liquidity-derived estimates only—not executable quotes. Constant-product approximation; CLMM ticks and routing are not modeled.</p>
        </Card>
      </section>

      <section className="support-cards">
        <Card className="support-card">
          <div className="panel-heading">
            <div><h2>Peg &amp; realized volatility</h2><p>Liquidity-weighted verified stable pools</p></div>
            <span className={`oracle-indicator ${data.snapshot_freshness === "fresh" ? "oracle-available" : ""}`} aria-hidden="true" />
          </div>
          <p className="support-value font-mono tabular-nums">
            {formatPrice(price)} <small>24h vol {formatCompactUsd(volume24hUsd)}</small>
          </p>
          <span className="support-timestamp">
            Verified stable liquidity {formatCompactUsd(snapshot?.total_liquidity_usd ?? null)}
          </span>
        </Card>
        <Card className="support-card">
          <div className="panel-heading">
            <div><h2>Holder concentration</h2><p>Latest observed top-10 share</p></div>
          </div>
          <p className="support-value font-mono tabular-nums">{formatPercent(holderShare)} <small>share of observed supply</small></p>
        </Card>
      </section>

      <p className="attribution-line">Data by CoinGecko API <span>·</span> Gauntlet / Chaos Labs–aligned six-pillar model · read-only monitoring.</p>
    </main>
  );
}
