"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowDownRight, ArrowRight, ArrowUpRight, BellRing } from "lucide-react";
import { StatusBadge } from "@/components/StatusBadge";
import type { HealthStatus, OverviewHistoryPoint } from "@/lib/data";
import {
  formatBps,
  formatCompactUsd,
  formatDateTime,
  formatPercent,
  formatUsd,
  formatUtcTick,
} from "@/lib/format";

export interface OverviewAssetView {
  symbol: string;
  name: string;
  token_standard: "SPL" | "Token-2022";
  dex_price_usd: number | null;
  deviation_bps: number | null;
  total_liquidity_usd: number | null;
  liquidity_24h_change_pct: number | null;
  exit_depth_2pct_usd: number | null;
  slippage_10m_pct: number | null;
  persistence_1h_pct: number | null;
  sell_pressure_ratio: number | null;
  recommended_supply_cap_usd: number | null;
  suggested_max_ltv_pct: number | null;
  suggested_liquidation_threshold_pct: number | null;
  worst_pool_dominance_pct: number | null;
  volatility_24h_pct: number | null;
  score: number | null;
  status: HealthStatus;
  guardrail_label: string;
}

export interface OverviewAlertView {
  id: number;
  symbol: string;
  triggered_at: string | null;
  new_status: string;
  peg_health_score: number | null;
  trigger_reason: string;
}

const PILL_ORDER = ["USDe", "USDC", "USDT", "USDG", "PYUSD", "USD1", "USDS"];

const STATUS_BAR_COLOR: Record<HealthStatus, string> = {
  Normal: "#34D399",
  Watch: "#F3A257",
  Warning: "#BB7125",
  Critical: "#F87171",
  Unknown: "#6E7681",
};

function AreaPriceTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: Array<{ value: number | null }>;
  label?: string;
}) {
  if (!active || !payload?.length) return null;
  const price = payload[0]?.value ?? null;
  return (
    <div className="chart-tooltip">
      <p>{label ? `${formatUtcTick(label)} UTC` : "Observation"}</p>
      <div className="chart-tooltip-line">
        <span>DEX Price</span>
        <strong>{price === null ? "Unavailable" : `$${price.toFixed(6)}`}</strong>
      </div>
    </div>
  );
}

function ChangeDelta({ value }: { value: number | null }) {
  if (value === null) return <span className="metric-subtle">24h —</span>;
  const Icon = value < 0 ? ArrowDownRight : ArrowUpRight;
  return (
    <span className={value < 0 ? "trend-negative" : "trend-positive"}>
      <Icon size={13} aria-hidden="true" />
      {formatPercent(value, 1)} 24h
    </span>
  );
}

export function OverviewInteractive({
  assets,
  histories,
  latestAlert,
}: {
  assets: OverviewAssetView[];
  histories: Record<string, OverviewHistoryPoint[]>;
  latestAlert: OverviewAlertView | null;
}) {
  const spotlightAssets = useMemo(() => assets.slice(0, 3), [assets]);

  const orderedPills = useMemo(() => {
    const bySymbol = new Map(assets.map((asset) => [asset.symbol, asset]));
    const ordered: OverviewAssetView[] = [];
    for (const symbol of PILL_ORDER) {
      const match = bySymbol.get(symbol);
      if (match) ordered.push(match);
    }
    for (const asset of assets) {
      if (!PILL_ORDER.includes(asset.symbol)) ordered.push(asset);
    }
    return ordered;
  }, [assets]);

  const [selectedSymbol, setSelectedSymbol] = useState<string>(
    spotlightAssets[0]?.symbol ?? orderedPills[0]?.symbol ?? "USDe",
  );

  const selectedAsset = useMemo(
    () => assets.find((asset) => asset.symbol === selectedSymbol) ?? assets[0] ?? null,
    [assets, selectedSymbol],
  );

  const chartPoints = useMemo(
    () => (selectedAsset ? (histories[selectedAsset.symbol] ?? []) : []),
    [histories, selectedAsset],
  );

  const nonNullPriceCount = useMemo(
    () =>
      chartPoints.filter(
        (point) => point.dex_price_usd !== null && Number.isFinite(point.dex_price_usd),
      ).length,
    [chartPoints],
  );

  const priceDomain: [string, string] = [
    "dataMin - 0.0005",
    "dataMax + 0.0005",
  ];

  return (
    <div className="overview-flow">
      {/* Section 1: Priority Risk Spotlight */}
      <section aria-labelledby="spotlight-heading">
        <div className="section-heading">
          <div>
            <h2 id="spotlight-heading">Priority Risk Spotlight</h2>
          </div>
          <span className="section-side-note">{assets.length} tracked</span>
        </div>
        <div className="spotlight-grid">
          {spotlightAssets.map((asset) => (
            <Link
              key={asset.symbol}
              href={`/assets/${encodeURIComponent(asset.symbol)}`}
              className="panel spotlight-card"
            >
              <div className="spotlight-top">
                <div className="spotlight-identity">
                  <span className="spotlight-symbol">{asset.symbol}</span>
                  <span className="spotlight-name">{asset.name}</span>
                </div>
                <StatusBadge status={asset.status} />
              </div>

              <div className="spotlight-metrics">
                <div>
                  <span className="field-label">Peg-Health Score</span>
                  <strong className="spotlight-score tabular-nums">
                    {asset.score === null ? "—" : asset.score.toFixed(1)}
                    {asset.score !== null ? <small> / 100</small> : null}
                  </strong>
                </div>
                <div className="spotlight-price-col">
                  <span className="field-label">DEX Price</span>
                  <strong className="spotlight-price tabular-nums">{formatUsd(asset.dex_price_usd, 4)}</strong>
                  <small><ChangeDelta value={asset.liquidity_24h_change_pct} /></small>
                </div>
              </div>

              <div
                className="score-track"
                aria-label={asset.score === null ? "Score unavailable" : `Score ${asset.score.toFixed(1)} out of 100`}
              >
                <span
                  className="score-fill"
                  style={{
                    width: `${asset.score ?? 0}%`,
                    backgroundColor: STATUS_BAR_COLOR[asset.status],
                  }}
                />
              </div>

              <div className="spotlight-guardrail">
                <span>
                  {asset.suggested_max_ltv_pct === null
                    ? asset.guardrail_label
                    : `${asset.suggested_max_ltv_pct}% LTV / ${asset.suggested_liquidation_threshold_pct ?? "—"}% LT · cap ${formatCompactUsd(asset.recommended_supply_cap_usd)}`}
                </span>
                <ArrowRight size={13} aria-hidden="true" />
              </div>
              <p className="spotlight-diagnosis">{asset.guardrail_label}</p>
            </Link>
          ))}
        </div>
      </section>

      {/* Section 2: Interactive Asset Chart & Cross-Asset Health Bars */}
      {selectedAsset ? (
        <section className="section-block" aria-labelledby="interactive-chart-heading">
          <div className="section-heading">
            <div>
              <h2 id="interactive-chart-heading">Asset Peg &amp; Health Explorer</h2>
            </div>
          </div>

          <div className="asset-pill-row" role="tablist" aria-label="Select stablecoin">
            {orderedPills.map((asset) => {
              const isSelected = asset.symbol === selectedAsset.symbol;
              return (
                <button
                  key={asset.symbol}
                  type="button"
                  role="tab"
                  aria-selected={isSelected}
                  className={`asset-selector-pill${isSelected ? " asset-selector-pill-active" : ""}`}
                  onClick={() => setSelectedSymbol(asset.symbol)}
                >
                  <span>{asset.symbol}</span>
                  <span
                    className="pill-status-dot"
                    style={{ backgroundColor: STATUS_BAR_COLOR[asset.status] }}
                    aria-hidden="true"
                  />
                </button>
              );
            })}
          </div>

          <div className="panel chart-explorer-card">
            <div className="explorer-kpi-strip">
              <div className="explorer-kpi">
                <span className="field-label">DEX Price &amp; 1h Persistence</span>
                <div className="explorer-kpi-main">
                  <strong className="tabular-nums">{formatUsd(selectedAsset.dex_price_usd, 4)}</strong>
                  <span className="explorer-kpi-sub tabular-nums">
                    {formatBps(selectedAsset.deviation_bps)} vs $1.00 ·{" "}
                    {formatPercent(
                      selectedAsset.persistence_1h_pct === null
                        ? null
                        : selectedAsset.persistence_1h_pct * 100,
                      0,
                    )}{" "}
                    of 1h off-peg
                  </span>
                </div>
              </div>

              <div className="explorer-kpi">
                <span className="field-label">Peg-Health Score</span>
                <div className="explorer-kpi-main">
                  <strong className="tabular-nums">
                    {selectedAsset.score === null ? "—" : selectedAsset.score.toFixed(1)}
                    {selectedAsset.score !== null ? <small> / 100</small> : null}
                  </strong>
                  <StatusBadge status={selectedAsset.status} />
                </div>
              </div>

              <div className="explorer-kpi">
                <span className="field-label">Safe Supply Cap &amp; $10M Slippage</span>
                <div className="explorer-kpi-main">
                  <strong className="tabular-nums">{formatCompactUsd(selectedAsset.recommended_supply_cap_usd)}</strong>
                  <span className="explorer-kpi-sub tabular-nums">
                    $10M exit {formatPercent(selectedAsset.slippage_10m_pct, 2)}
                  </span>
                </div>
              </div>
            </div>

            {nonNullPriceCount === 0 ? (
              <div className="chart-empty">Recent price history is unavailable for {selectedAsset.symbol}.</div>
            ) : (
              <div className="explorer-chart-wrap h-[240px] w-full min-w-0">
                <ResponsiveContainer width="100%" height={240} minWidth={0}>
                  <AreaChart data={chartPoints} margin={{ top: 14, right: 12, bottom: 4, left: 0 }}>
                    <defs>
                      <linearGradient id="pegAreaGradient" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#2E5CB8" stopOpacity={0.38} />
                        <stop offset="95%" stopColor="#2E5CB8" stopOpacity={0.02} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid stroke="var(--border)" strokeDasharray="3 5" vertical={false} />
                    <XAxis dataKey="captured_at" tickFormatter={formatUtcTick} minTickGap={52} />
                    <YAxis
                      domain={priceDomain}
                      width={74}
                      tickFormatter={(value: number) => `$${value.toFixed(4)}`}
                    />
                    <Tooltip content={<AreaPriceTooltip />} />
                    <ReferenceLine
                      y={1}
                      stroke="var(--highlight)"
                      strokeDasharray="4 4"
                      label={{ value: "$1.00 peg", fill: "var(--highlight)", fontSize: 11, position: "insideTopLeft" }}
                    />
                    <Area
                      type="monotone"
                      dataKey="dex_price_usd"
                      stroke="var(--accent)"
                      strokeWidth={2}
                      fill="url(#pegAreaGradient)"
                      isAnimationActive={false}
                      dot={nonNullPriceCount <= 2 ? { r: 3, fill: "#2E5CB8", strokeWidth: 0 } : false}
                      activeDot={{ r: 4, fill: "var(--accent)", stroke: "var(--text)" }}
                      connectNulls={false}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            )}

            <div className="explorer-card-footer">
              <span className="explorer-asset-caption">
                {selectedAsset.symbol} · {selectedAsset.name} ({selectedAsset.token_standard})
              </span>
              <Link className="explorer-detail-link" href={`/assets/${encodeURIComponent(selectedAsset.symbol)}`}>
                View full asset breakdown <ArrowRight size={14} aria-hidden="true" />
              </Link>
            </div>
          </div>

          {/* Cross-Asset Visual Bar List */}
          <div className="panel cross-asset-bars" aria-label="Cross-asset Peg-Health Score comparison">
            {assets.map((asset) => {
              const isSelected = asset.symbol === selectedAsset.symbol;
              const widthPct = asset.score === null ? 0 : Math.max(4, Math.min(100, asset.score));
              return (
                <button
                  key={asset.symbol}
                  type="button"
                  onClick={() => setSelectedSymbol(asset.symbol)}
                  className={`cross-bar-row${isSelected ? " cross-bar-row-active" : ""}`}
                >
                  <span className="cross-bar-label">
                    <strong>{asset.symbol}</strong>
                    <small>{asset.status}</small>
                  </span>
                  <span className="cross-bar-track" aria-hidden="true">
                    <span
                      className="cross-bar-fill"
                      style={{
                        width: `${widthPct}%`,
                        backgroundColor: STATUS_BAR_COLOR[asset.status],
                      }}
                    />
                  </span>
                  <span className="cross-bar-score tabular-nums">
                    {asset.score === null ? "—" : asset.score.toFixed(1)}
                  </span>
                </button>
              );
            })}
          </div>
        </section>
      ) : null}

      {/* Section 3: Single Alert Strip + Clean 7-Asset Risk Table */}
      <section className="section-block" aria-labelledby="risk-table-heading">
        {latestAlert ? (
          <div className="panel single-alert-banner" role="status">
            <div className="single-alert-left">
              <BellRing size={15} className="single-alert-icon" aria-hidden="true" />
              <StatusBadge status={(latestAlert.new_status as HealthStatus) ?? "Warning"} />
              <p className="single-alert-copy">
                <Link href={`/assets/${encodeURIComponent(latestAlert.symbol)}`}>
                  <strong>{latestAlert.symbol}</strong>
                </Link>{" "}
                <span>{latestAlert.trigger_reason}</span>
              </p>
            </div>
            <div className="single-alert-right">
              <time className="tabular-nums">{formatDateTime(latestAlert.triggered_at)}</time>
              <Link href="/brief" className="single-alert-link">
                Weekly Brief <ArrowRight size={12} aria-hidden="true" />
              </Link>
            </div>
          </div>
        ) : null}

        <div className="section-heading">
          <div>
            <h2 id="risk-table-heading">Stablecoin Risk Matrix</h2>
          </div>
        </div>

        <div className="panel table-panel">
          <div className="table-scroll">
            <table className="data-table overview-matrix-table">
              <thead>
                <tr>
                  <th scope="col">Asset</th>
                  <th scope="col">Health Score</th>
                  <th scope="col">DEX Price</th>
                  <th scope="col">$10M Slippage</th>
                  <th scope="col">Safe Supply Cap</th>
                  <th scope="col">LTV / LT Guardrail</th>
                  <th scope="col">Details</th>
                </tr>
              </thead>
              <tbody>
                {assets.map((asset) => (
                  <tr key={asset.symbol}>
                    <th scope="row">
                      <div className="matrix-asset-cell">
                        <Link href={`/assets/${encodeURIComponent(asset.symbol)}`} className="matrix-asset-link">
                          <strong>{asset.symbol}</strong>
                          <span>{asset.name}</span>
                        </Link>
                        <span className="token-standard-tag">{asset.token_standard}</span>
                      </div>
                    </th>
                    <td>
                      <div className="matrix-score-cell">
                        <strong className="tabular-nums">
                          {asset.score === null ? "—" : asset.score.toFixed(1)}
                        </strong>
                        <StatusBadge status={asset.status} />
                      </div>
                    </td>
                    <td>
                      <div className="matrix-dual-cell">
                        <strong className="tabular-nums">{formatUsd(asset.dex_price_usd, 4)}</strong>
                        <small className="tabular-nums">{formatBps(asset.deviation_bps)}</small>
                      </div>
                    </td>
                    <td className="tabular-nums">
                      {formatPercent(asset.slippage_10m_pct, 2)}
                    </td>
                    <td className="tabular-nums">
                      {formatCompactUsd(asset.recommended_supply_cap_usd)}
                    </td>
                    <td>
                      <div className="matrix-guardrail-cell">
                        <span className="tabular-nums">
                          {asset.suggested_max_ltv_pct === null
                            ? "Pause pending evidence"
                            : `${asset.suggested_max_ltv_pct}% LTV / ${asset.suggested_liquidation_threshold_pct ?? "—"}% LT`}
                        </span>
                        <span>{asset.guardrail_label}</span>
                      </div>
                    </td>
                    <td>
                      <Link href={`/assets/${encodeURIComponent(asset.symbol)}`} className="matrix-details-link">
                        Details <ArrowRight size={12} aria-hidden="true" />
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </div>
  );
}
