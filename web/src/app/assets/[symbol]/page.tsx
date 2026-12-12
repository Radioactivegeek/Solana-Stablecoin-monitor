import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ArrowLeft, ArrowUpRight, CircleHelp, Database, ExternalLink, ShieldCheck } from "lucide-react";
import { AssetVisuals } from "@/components/AssetVisuals";
import { CopyAddress } from "@/components/CopyAddress";
import { FreshnessBadge } from "@/components/FreshnessBadge";
import { PriceCharts } from "@/components/PriceCharts";
import { StatusBadge } from "@/components/StatusBadge";
import { getAssetData, type HealthStatus, type JsonRecord } from "@/lib/data";
import { formatCompactUsd, formatDateTime, formatPercent, formatPrice, formatUsd, humanizeSignalName } from "@/lib/format";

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

function rawMetric(signal: JsonRecord | null): string {
  const raw = record(signal?.raw);
  if (!raw) return "Raw observation unavailable";
  const entries = Object.entries(raw).filter(([, value]) => value !== null && value !== undefined);
  if (!entries.length) return "Raw observation unavailable";
  return entries.map(([key, value]) => {
    const label = key.replaceAll("_", " ");
    if (typeof value !== "number") return `${label}: ${String(value)}`;
    if (key.includes("pct") || key.includes("spread") || key.includes("share")) return `${label}: ${value.toFixed(3)}%`;
    if (key.includes("delta") || key.includes("pts")) return `${label}: ${value.toFixed(3)} pts`;
    if (key.includes("usd")) return `${label}: ${formatUsd(value, 6)}`;
    if (key.includes("age") || key.includes("sec")) return `${label}: ${value.toFixed(1)} sec`;
    return `${label}: ${value.toFixed(3)}`;
  }).join(" · ");
}

function AuthorityBadge({ label, value }: { label: string; value: boolean | null }) {
  const state = value === null ? "unknown" : value ? "active" : "inactive";
  const text = value === null ? "Unknown" : value ? "Active" : "Inactive";
  return <span className={`authority-badge authority-${state}`}><span aria-hidden="true" />{label}: {text}</span>;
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
  const protocolVectors = Array.isArray(guidance?.vectors)
    ? guidance.vectors.map(record).filter((vector): vector is JsonRecord => vector !== null)
    : [];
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
          <strong className="detail-score tabular-nums">{healthScore === null ? "—" : healthScore.toFixed(1)}<small>{healthScore === null ? "" : " / 100"}</small></strong>
          <span>{availableCount}/6 pillars available</span>
        </div>
      </header>

      <section className="asset-overview-strip" aria-label="Current asset measurements">
        <div className="asset-overview-cell">
          <span className="field-label">DEX price vs $1.00</span>
          <strong className="tabular-nums">{formatPrice(price)}</strong>
          <small>{priceDeviation === null ? "Deviation unavailable" : `${priceDeviation > 0 ? "+" : ""}${(priceDeviation * 100).toFixed(2)} bps from peg`}</small>
        </div>
        <div className="asset-overview-cell">
          <span className="field-label">2% exit depth</span>
          <strong className="tabular-nums">{formatCompactUsd(numberValue(exitDepthRaw?.exit_depth_2pct_usd))}</strong>
          <small>24h vol {formatPercent(numberValue(pegRaw?.volatility_24h_pct))}</small>
        </div>
        <div className="asset-overview-cell">
          <span className="field-label">Tracked liquidity</span>
          <strong className="tabular-nums">{formatCompactUsd(snapshot?.total_liquidity_usd ?? null)}</strong>
          <small>24h change {formatPercent(snapshot?.liquidity_24h_change_pct ?? null)}</small>
        </div>
        <div className="asset-overview-cell">
          <span className="field-label">Observed at</span>
          <strong className="detail-observed">{formatDateTime(snapshot?.captured_at ?? null)}</strong>
          <small>
            <FreshnessBadge
              freshness={data.snapshot_freshness}
              ageSeconds={data.snapshot_age_sec}
            />
          </small>
        </div>
      </section>

      <section className="section-block" aria-labelledby="guardrail-card-heading">
        <div className="section-heading">
          <div>
            <h2 id="guardrail-card-heading">Protocol Parameter Guardrail</h2>
            <p>Deterministic Gauntlet / Chaos Labs–aligned recommendations from the current pillar evidence.</p>
          </div>
          <span className="section-side-note">
            {typeof parameters?.guardrail_action === "string" ? parameters.guardrail_action : "Evidence unavailable"}
          </span>
        </div>
        <div className="panel protocol-parameter-card">
          <div className="parameter-grid">
            <div>
              <span className="field-label">Suggested Max LTV</span>
              <strong className="tabular-nums">
                {numberValue(parameters?.suggested_max_ltv_pct) === null
                  ? "Pause"
                  : `${numberValue(parameters?.suggested_max_ltv_pct)}%`}
              </strong>
              <small>By risk-tier band</small>
            </div>
            <div>
              <span className="field-label">Liquidation Threshold</span>
              <strong className="tabular-nums">
                {numberValue(parameters?.suggested_liquidation_threshold_pct) === null
                  ? "—"
                  : `${numberValue(parameters?.suggested_liquidation_threshold_pct)}%`}
              </strong>
              <small>Suggested threshold</small>
            </div>
            <div>
              <span className="field-label">Safe Supply Cap</span>
              <strong className="tabular-nums">{formatCompactUsd(numberValue(parameters?.recommended_supply_cap_usd))}</strong>
              <small>Depth-scaled by band</small>
            </div>
            <div>
              <span className="field-label">1h Peg Persistence</span>
              <strong className="tabular-nums">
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
        </div>
      </section>

      <section className="mint-panel panel">
        <div className="mint-identity">
          <span className="field-label">Verified mint address</span>
          {asset.mint_address ? (
            <div className="mint-address-row">
              <code title={asset.mint_address}>{asset.mint_address}</code>
              <CopyAddress value={asset.mint_address} />
              {mintLink ? <a className="icon-button external-link" href={mintLink} target="_blank" rel="noreferrer">Solscan <ExternalLink size={13} aria-hidden="true" /></a> : null}
            </div>
          ) : <strong className="missing-text">Mint address unavailable</strong>}
        </div>
        <div className="authority-group" aria-label="Mint authorities">
          <AuthorityBadge label="Mint authority" value={asset.mint_authority_active} />
          <AuthorityBadge label="Freeze authority" value={asset.freeze_authority_active} />
        </div>
      </section>

      <section className="section-block" aria-labelledby="signals-heading">
        <div className="section-heading">
          <div>
            <h2 id="signals-heading">Six institutional pillars</h2>
            <p>Measured inputs, pillar sub-scores, and normalized weights (25% / 25% / 20% / 15% / 10% / 5%).</p>
          </div>
          <span className="section-side-note">
            {availableCount} available · {breachedCount === null ? "—" : breachedCount} breached
          </span>
        </div>
        <div className="signal-grid">
          {signalNames.map((name) => {
            const signal = getSignal(signalContainer, name);
            const available = signal?.available === true;
            const score = numberValue(signal?.score);
            const weight = numberValue(signal?.effective_weight_pct);
            const tier = typeof signal?.tier === "string" ? signal.tier : null;
            return (
              <article className={`signal-panel panel ${!available ? "signal-unavailable" : ""}`} key={name}>
                <div className="signal-panel-header">
                  <h3>{humanizeSignalName(name)}</h3>
                  {available && tier ? <span className={`signal-tier ${tier.toLowerCase()}`}>{tier}</span> : <CircleHelp size={16} aria-label="Unavailable signal" />}
                </div>
                <p className="signal-raw">
                  {available
                    ? rawMetric(signal)
                    : data.snapshot_freshness === "stale"
                      ? "Unavailable (stale snapshot)"
                      : "Unavailable (renormalized)"}
                </p>
                <div className="signal-metrics">
                  <div>
                    <span className="field-label">Health sub-score</span>
                    <strong className="tabular-nums">{score === null ? "—" : `${score.toFixed(1)} / 100`}</strong>
                  </div>
                  <div>
                    <span className="field-label">Effective weight</span>
                    <strong className="tabular-nums">{weight === null ? "—" : `${weight.toFixed(2)}%`}</strong>
                  </div>
                  <div>
                    <span className="field-label">Base weight</span>
                    <strong className="tabular-nums">{PILLAR_WEIGHTS[name]}%</strong>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      </section>

      <section className="section-block" aria-labelledby="protocol-guardrails-heading">
        <div className="section-heading">
          <div>
            <h2 id="protocol-guardrails-heading">Protocol &amp; Issuer Risk Guardrails (Economic Logic Checks)</h2>
            <p>Decision-support patterns for lending/borrowing risk and issuer operations; not smart-contract audit findings.</p>
          </div>
          <span className="section-side-note">
            {data.snapshot_freshness === "stale" ? "Stale evidence" : guidance ? "Recorded guidance" : "Unavailable"}
          </span>
        </div>
        <div className="panel protocol-guardrails-panel">
          {protocolVectors.length === 0 ? (
            <p className="protocol-guardrails-empty">
              {data.snapshot_freshness === "stale"
                ? "The latest snapshot is stale. No current economic pattern is inferred."
                : "Protocol guardrail evidence is unavailable for this snapshot."}
            </p>
          ) : (
            <div className="protocol-vector-list">
              {protocolVectors.map((vector) => {
                const vectorId = typeof vector.id === "string" ? vector.id : "unknown-vector";
                const state = typeof vector.state === "string" ? vector.state : "unknown";
                const evidence = Array.isArray(vector.evidence)
                  ? vector.evidence.filter((item): item is string => typeof item === "string")
                  : [];
                const recommendations = record(vector.recommended_guardrails);
                return (
                  <article className="protocol-vector" key={vectorId}>
                    <div className="protocol-vector-heading">
                      <h3>{typeof vector.label === "string" ? vector.label : "Economic risk pattern"}</h3>
                      <span className={`protocol-vector-state protocol-vector-${state}`}>
                        {state === "baseline" ? "Normal baseline" : state === "not_active" ? "Not active" : state}
                      </span>
                    </div>
                    <p>{typeof vector.summary === "string" ? vector.summary : "Evidence unavailable."}</p>
                    {evidence.length ? (
                      <ul className="protocol-vector-evidence">
                        {evidence.map((item, index) => <li key={`${vectorId}-evidence-${index}`}>{item}</li>)}
                      </ul>
                    ) : null}
                    {recommendations ? (
                      <dl className="protocol-vector-actions">
                        <div>
                          <dt>Lending / borrowing</dt>
                          <dd>{typeof recommendations.lending_protocols === "string" ? recommendations.lending_protocols : "Review under local risk policy; evidence unavailable."}</dd>
                        </div>
                        <div>
                          <dt>Stablecoin issuer</dt>
                          <dd>{typeof recommendations.issuers === "string" ? recommendations.issuers : "Review under issuer policy; evidence unavailable."}</dd>
                        </div>
                      </dl>
                    ) : null}
                  </article>
                );
              })}
            </div>
          )}
          <p className="protocol-guardrails-disclaimer">
            {typeof guidance?.disclaimer === "string"
              ? guidance.disclaimer
              : "Potential economic/logic failure patterns are decision-support only, not smart-contract audits, exploit findings, or guarantees of loss prevention."}
            {" "}Authority states are registry metadata, not independent proof of a current exploit.
          </p>
        </div>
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
            <h2 id="pools-heading">Solana pools & depth estimates</h2>
            <p>Latest tracked pool observations associated with this asset.</p>
          </div>
          <span className="section-side-note">{data.pools.length} pools</span>
        </div>
        <div className="panel table-panel">
          {data.pools.length === 0 ? (
            <div className="empty-state"><Database size={18} aria-hidden="true" /><p>No associated pool observations are available.</p></div>
          ) : (
            <div className="table-scroll">
              <table className="data-table pools-table">
                <thead>
                  <tr>
                    <th scope="col">Pool / DEX</th>
                    <th scope="col">Pair</th>
                    <th scope="col">Liquidity</th>
                    <th scope="col">Stable-pair dominance</th>
                    <th scope="col">Est. depth @ 1%</th>
                    <th scope="col">Est. depth @ 2%</th>
                    <th scope="col">Est. depth @ 5%</th>
                  </tr>
                </thead>
                <tbody>
                  {data.pools.map((pool) => (
                    <tr key={pool.pool_address}>
                      <td>
                        <strong>{pool.dex_name ?? "DEX unavailable"}</strong>
                        <a className="pool-address" href={`https://solscan.io/account/${encodeURIComponent(pool.pool_address)}`} target="_blank" rel="noreferrer">
                          {pool.pool_address.slice(0, 5)}…{pool.pool_address.slice(-5)} <ArrowUpRight size={12} aria-hidden="true" />
                        </a>
                        {pool.is_canary_pool ? <span className="canary-pill">Designated canary</span> : null}
                        {pool.below_scoring_minimum ? <span className="canary-pill">Below $100k skew minimum</span> : null}
                      </td>
                      <td className="tabular-nums">{pool.base_symbol ?? "—"} / {pool.quote_symbol ?? "—"}</td>
                      <td className="tabular-nums">{formatCompactUsd(pool.liquidity_usd)}</td>
                      <td className="tabular-nums">{formatPercent(pool.dominance_pct)}</td>
                      {[1, 2, 5].map((impact) => {
                        const estimate = pool.impact_depth_estimates.find((depth) => depth.price_impact_pct === impact);
                        return <td className="tabular-nums estimate-cell" key={impact}>{formatUsd(estimate?.estimated_depth_usd ?? null, 0)}</td>;
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="estimate-footnote"><ShieldCheck size={14} aria-hidden="true" /> Depth values are liquidity-derived estimates only—not executable quotes. Constant-product approximation; CLMM ticks and routing are not modeled.</p>
        </div>
      </section>

      <section className="support-cards">
        <article className="panel support-card">
          <div className="panel-heading">
            <div><h2>Peg &amp; realized volatility</h2><p>Liquidity-weighted verified stable pools</p></div>
            <span className={`oracle-indicator ${data.snapshot_freshness === "fresh" ? "oracle-available" : ""}`} aria-hidden="true" />
          </div>
          <p className="support-value">
            {formatPrice(price)} <small>24h vol {formatPercent(numberValue(pegRaw?.volatility_24h_pct))}</small>
          </p>
          <span className="support-timestamp">
            Verified stable liquidity {formatCompactUsd(snapshot?.total_liquidity_usd ?? null)}
          </span>
        </article>
        <article className="panel support-card">
          <div className="panel-heading">
            <div><h2>Holder concentration</h2><p>Latest observed top-10 share</p></div>
          </div>
          <p className="support-value tabular-nums">{formatPercent(holderShare)} <small>share of observed supply</small></p>
          <span className="support-timestamp">Observed {formatDateTime(data.holder_snapshot?.captured_at ?? null)}</span>
        </article>
      </section>

      <p className="attribution-line">Data by CoinGecko API <span>·</span> Gauntlet / Chaos Labs–aligned six-pillar model · read-only monitoring.</p>
    </main>
  );
}
