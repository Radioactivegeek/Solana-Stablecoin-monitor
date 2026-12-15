"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowDownRight, ArrowRight, ArrowUpRight, BellRing } from "lucide-react";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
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

const STATUS_COLOR: Record<HealthStatus, string> = {
  Normal: "#34D399",
  Watch: "#F3A257",
  Warning: "#BB7125",
  Critical: "#F87171",
  Unknown: "#6E7681",
};

const pegChartConfig: ChartConfig = {
  dex_price_usd: {
    label: "DEX Price",
    color: "#2E5CB8",
  },
};

function ScoreRadialRing({
  score,
  status,
}: {
  score: number | null;
  status: HealthStatus;
}) {
  const size = 52;
  const strokeWidth = 4.5;
  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;
  const clamped = score === null ? 0 : Math.max(0, Math.min(100, score));
  const dashOffset = circumference - (clamped / 100) * circumference;
  const strokeColor = STATUS_COLOR[status];

  return (
    <div
      className="relative inline-flex items-center justify-center shrink-0"
      style={{ width: size, height: size }}
      aria-label={score === null ? "Score unavailable" : `Peg-Health Score ${score.toFixed(1)} out of 100`}
    >
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="-rotate-90">
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="#1E2433"
          strokeWidth={strokeWidth}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={strokeColor}
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={dashOffset}
        />
      </svg>
      <span className="absolute font-mono tabular-nums text-[12px] font-semibold text-foreground">
        {score === null ? "—" : score.toFixed(0)}
      </span>
    </div>
  );
}

function PriceSparkline({
  points,
  status,
}: {
  points: OverviewHistoryPoint[];
  status: HealthStatus;
}) {
  const values = points
    .map((point) => point.dex_price_usd)
    .filter((value): value is number => value !== null && Number.isFinite(value));

  const width = 68;
  const height = 22;

  if (values.length < 2) {
    return (
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
        <line x1={2} y1={height / 2} x2={width - 2} y2={height / 2} stroke="#1E2433" strokeWidth={1.5} strokeDasharray="2 2" />
      </svg>
    );
  }

  const recent = values.slice(-24);
  const min = Math.min(...recent);
  const max = Math.max(...recent);
  const span = max - min;
  const padY = 3;
  const innerH = height - padY * 2;
  const coords = recent.map((value, idx) => {
    const x = 2 + (idx / (recent.length - 1)) * (width - 4);
    const y = span < 1e-7 ? height / 2 : padY + innerH - ((value - min) / span) * innerH;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });

  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
      <polyline
        fill="none"
        stroke={STATUS_COLOR[status]}
        strokeWidth={1.6}
        strokeLinecap="round"
        strokeLinejoin="round"
        points={coords.join(" ")}
      />
    </svg>
  );
}

function ChangeDelta({ value }: { value: number | null }) {
  if (value === null) return <span className="text-muted-foreground font-mono text-[11px]">24h —</span>;
  const Icon = value < 0 ? ArrowDownRight : ArrowUpRight;
  return (
    <span
      className={`inline-flex items-center gap-0.5 font-mono tabular-nums text-[11px] ${
        value < 0 ? "text-[#F87171]" : "text-[#34D399]"
      }`}
    >
      <Icon size={12} aria-hidden="true" />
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
      {/* Section 1: Priority Risk Spotlight (3 shadcn Cards with 52px radial rings) */}
      <section aria-labelledby="spotlight-heading">
        <div className="section-heading">
          <div>
            <h2 id="spotlight-heading">Priority Risk Spotlight</h2>
          </div>
          <span className="section-side-note font-mono">{assets.length} tracked</span>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3.5">
          {spotlightAssets.map((asset) => (
            <Link
              key={asset.symbol}
              href={`/assets/${encodeURIComponent(asset.symbol)}`}
              className="group block outline-none"
            >
              <Card className="bento-frame bento-frame-ticks h-full p-4 gap-3.5 transition-colors hover:bg-secondary/40 group-focus-visible:ring-2 group-focus-visible:ring-ring">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-lg font-semibold tracking-tight text-foreground">
                        {asset.symbol}
                      </span>
                      <StatusBadge status={asset.status} />
                    </div>
                    <p className="mt-0.5 truncate text-xs text-muted-foreground">{asset.name}</p>
                  </div>
                  <ScoreRadialRing score={asset.score} status={asset.status} />
                </div>

                <div className="flex items-baseline justify-between gap-2 border-y border-border/70 py-2.5">
                  <div>
                    <span className="block text-[11px] text-muted-foreground">DEX Price</span>
                    <strong className="font-mono tabular-nums text-sm font-semibold text-foreground">
                      {formatUsd(asset.dex_price_usd, 4)}
                    </strong>
                  </div>
                  <div className="text-right">
                    <span className="block text-[11px] text-muted-foreground">Score · Liquidity</span>
                    <div className="flex items-center justify-end gap-2">
                      <span className="font-mono tabular-nums text-xs text-foreground">
                        {asset.score === null ? "—" : asset.score.toFixed(1)}
                      </span>
                      <ChangeDelta value={asset.liquidity_24h_change_pct} />
                    </div>
                  </div>
                </div>

                <div className="flex items-center justify-between gap-2 rounded-lg border border-border bg-muted px-2.5 py-2 text-[11px] text-[#9BA4B0]">
                  <span className="font-mono tabular-nums truncate">
                    {asset.suggested_max_ltv_pct === null
                      ? "Max LTV: Pause · Cap: $0"
                      : `Max LTV ${asset.suggested_max_ltv_pct}% · Cap ${formatCompactUsd(asset.recommended_supply_cap_usd)}`}
                  </span>
                  <ArrowRight size={13} className="shrink-0 text-muted-foreground group-hover:text-highlight" aria-hidden="true" />
                </div>

                <p className="m-0 text-xs text-muted-foreground leading-snug">
                  {asset.guardrail_label}
                </p>
              </Card>
            </Link>
          ))}
        </div>
      </section>

      {/* Section 2: Interactive Asset Peg & Health Explorer */}
      {selectedAsset ? (
        <section className="section-block" aria-labelledby="interactive-chart-heading">
          <div className="section-heading">
            <div>
              <h2 id="interactive-chart-heading">Asset Peg &amp; Health Explorer</h2>
            </div>
          </div>

          <Tabs value={selectedAsset.symbol} onValueChange={setSelectedSymbol}>
            <TabsList aria-label="Select stablecoin">
              {orderedPills.map((asset) => (
                <TabsTrigger key={asset.symbol} value={asset.symbol}>
                  <span
                    className="h-1.5 w-1.5 rounded-full shrink-0"
                    style={{ backgroundColor: STATUS_COLOR[asset.status] }}
                    aria-hidden="true"
                  />
                  <span>{asset.symbol}</span>
                </TabsTrigger>
              ))}
            </TabsList>

            <Card className="bento-frame p-4 sm:p-5 gap-4">
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <Card className="bg-muted/80 p-3.5 gap-1">
                  <span className="text-[11px] font-medium text-muted-foreground">
                    DEX Price &amp; 1h Persistence
                  </span>
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <strong className="font-mono tabular-nums text-lg font-semibold text-foreground">
                      {formatUsd(selectedAsset.dex_price_usd, 4)}
                    </strong>
                    <span className="font-mono tabular-nums text-[11px] text-[#9BA4B0]">
                      {formatBps(selectedAsset.deviation_bps)} ·{" "}
                      {formatPercent(
                        selectedAsset.persistence_1h_pct === null
                          ? null
                          : selectedAsset.persistence_1h_pct * 100,
                        0,
                      )}{" "}
                      1h off-peg
                    </span>
                  </div>
                </Card>

                <Card className="bg-muted/80 p-3.5 gap-1">
                  <span className="text-[11px] font-medium text-muted-foreground">
                    Peg-Health Score
                  </span>
                  <div className="flex items-center justify-between gap-2">
                    <strong className="font-mono tabular-nums text-lg font-semibold text-foreground">
                      {selectedAsset.score === null ? "—" : selectedAsset.score.toFixed(1)}
                      {selectedAsset.score !== null ? (
                        <small className="text-xs font-normal text-muted-foreground"> / 100</small>
                      ) : null}
                    </strong>
                    <StatusBadge status={selectedAsset.status} />
                  </div>
                </Card>

                <Card className="bg-muted/80 p-3.5 gap-1">
                  <span className="text-[11px] font-medium text-muted-foreground">
                    Safe Supply Cap &amp; $10M Slippage
                  </span>
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <strong className="font-mono tabular-nums text-lg font-semibold text-foreground">
                      {formatCompactUsd(selectedAsset.recommended_supply_cap_usd)}
                    </strong>
                    <span className="font-mono tabular-nums text-[11px] text-[#9BA4B0]">
                      $10M exit {formatPercent(selectedAsset.slippage_10m_pct, 2)}
                    </span>
                  </div>
                </Card>
              </div>

              {nonNullPriceCount === 0 ? (
                <div className="chart-empty">
                  Recent price history is unavailable for {selectedAsset.symbol}.
                </div>
              ) : (
                <ChartContainer config={pegChartConfig} height={240}>
                  <AreaChart data={chartPoints} margin={{ top: 14, right: 12, bottom: 4, left: 0 }}>
                    <defs>
                      <linearGradient id="pegAreaGradient" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#2E5CB8" stopOpacity={0.38} />
                        <stop offset="95%" stopColor="#2E5CB8" stopOpacity={0.02} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid stroke="#1E2433" strokeDasharray="3 5" vertical={false} />
                    <XAxis dataKey="captured_at" tickFormatter={formatUtcTick} minTickGap={52} />
                    <YAxis
                      domain={priceDomain}
                      width={74}
                      tickFormatter={(value: number) => `$${value.toFixed(4)}`}
                    />
                    <ChartTooltip
                      content={
                        <ChartTooltipContent
                          labelFormatter={(label) =>
                            label ? `${formatUtcTick(String(label))} UTC` : "Observation"
                          }
                          valueFormatter={(value) =>
                            typeof value === "number" ? `$${value.toFixed(6)}` : "Unavailable"
                          }
                        />
                      }
                    />
                    <ReferenceLine
                      y={1}
                      stroke="#F3A257"
                      strokeDasharray="4 4"
                      label={{
                        value: "$1.00 peg",
                        fill: "#F3A257",
                        fontSize: 11,
                        position: "insideTopLeft",
                      }}
                    />
                    <Area
                      type="monotone"
                      dataKey="dex_price_usd"
                      name="DEX Price"
                      stroke="#2E5CB8"
                      strokeWidth={2}
                      fill="url(#pegAreaGradient)"
                      isAnimationActive={false}
                      dot={nonNullPriceCount <= 2 ? { r: 3, fill: "#2E5CB8", strokeWidth: 0 } : false}
                      activeDot={{ r: 4, fill: "#2E5CB8", stroke: "#C9D1D9" }}
                      connectNulls={false}
                    />
                  </AreaChart>
                </ChartContainer>
              )}

              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
                <span className="text-xs text-muted-foreground">
                  {selectedAsset.symbol} · {selectedAsset.name} ({selectedAsset.token_standard})
                </span>
                <Link
                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-highlight hover:underline underline-offset-4"
                  href={`/assets/${encodeURIComponent(selectedAsset.symbol)}`}
                >
                  View full asset breakdown <ArrowRight size={14} aria-hidden="true" />
                </Link>
              </div>
            </Card>
          </Tabs>

          {/* Horizontal Score Comparison Bars */}
          <Card className="mt-3 p-2.5" aria-label="Cross-asset Peg-Health Score comparison">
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
                        backgroundColor: STATUS_COLOR[asset.status],
                      }}
                    />
                  </span>
                  <span className="cross-bar-score font-mono tabular-nums">
                    {asset.score === null ? "—" : asset.score.toFixed(1)}
                  </span>
                </button>
              );
            })}
          </Card>
        </section>
      ) : null}

      {/* Section 3: Single Alert Strip + Clean 7-Asset Risk Matrix */}
      <section className="section-block" aria-labelledby="risk-table-heading">
        {latestAlert ? (
          <Card className="single-alert-banner mb-5" role="status">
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
              <time className="font-mono tabular-nums">{formatDateTime(latestAlert.triggered_at)}</time>
              <Link href="/brief" className="single-alert-link">
                Weekly Brief <ArrowRight size={12} aria-hidden="true" />
              </Link>
            </div>
          </Card>
        ) : null}

        <div className="section-heading">
          <div>
            <h2 id="risk-table-heading">Stablecoin Risk Matrix</h2>
          </div>
        </div>

        <Card className="bento-frame overflow-hidden">
          <CardContent className="p-0">
            <Table className="min-w-[920px]">
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead>Asset</TableHead>
                  <TableHead>Health Score</TableHead>
                  <TableHead>Trend</TableHead>
                  <TableHead>DEX Price</TableHead>
                  <TableHead>$10M Slippage</TableHead>
                  <TableHead>Safe Supply Cap</TableHead>
                  <TableHead>LTV / LT Guardrail</TableHead>
                  <TableHead className="text-right">Details</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {assets.map((asset) => (
                  <TableRow key={asset.symbol}>
                    <TableCell className="font-medium">
                      <div className="flex items-center gap-2">
                        <Link
                          href={`/assets/${encodeURIComponent(asset.symbol)}`}
                          className="inline-flex items-baseline gap-1.5 hover:text-highlight"
                        >
                          <strong className="text-foreground">{asset.symbol}</strong>
                          <span className="text-xs text-muted-foreground">{asset.name}</span>
                        </Link>
                        <Badge variant="outline" className="rounded px-1.5 py-0 font-mono text-[10px] text-muted-foreground">
                          {asset.token_standard}
                        </Badge>
                      </div>
                    </TableCell>
                    <TableCell>
                      <div className="flex items-center gap-2">
                        <strong className="font-mono tabular-nums text-foreground">
                          {asset.score === null ? "—" : asset.score.toFixed(1)}
                        </strong>
                        <StatusBadge status={asset.status} />
                      </div>
                    </TableCell>
                    <TableCell>
                      <PriceSparkline points={histories[asset.symbol] ?? []} status={asset.status} />
                    </TableCell>
                    <TableCell>
                      <div className="grid gap-0.5">
                        <strong className="font-mono tabular-nums text-foreground">
                          {formatUsd(asset.dex_price_usd, 4)}
                        </strong>
                        <small className="font-mono tabular-nums text-[11px] text-muted-foreground">
                          {formatBps(asset.deviation_bps)}
                        </small>
                      </div>
                    </TableCell>
                    <TableCell className="font-mono tabular-nums">
                      {formatPercent(asset.slippage_10m_pct, 2)}
                    </TableCell>
                    <TableCell className="font-mono tabular-nums">
                      {formatCompactUsd(asset.recommended_supply_cap_usd)}
                    </TableCell>
                    <TableCell>
                      <div className="grid gap-0.5">
                        <span className="font-mono tabular-nums text-foreground">
                          {asset.suggested_max_ltv_pct === null
                            ? "Pause pending evidence"
                            : `${asset.suggested_max_ltv_pct}% LTV / ${asset.suggested_liquidation_threshold_pct ?? "—"}% LT`}
                        </span>
                        <span className="text-[11px] text-muted-foreground">{asset.guardrail_label}</span>
                      </div>
                    </TableCell>
                    <TableCell className="text-right">
                      <Link
                        href={`/assets/${encodeURIComponent(asset.symbol)}`}
                        className="inline-flex items-center justify-end gap-1 text-xs font-semibold text-highlight hover:underline underline-offset-4"
                      >
                        Details <ArrowRight size={12} aria-hidden="true" />
                      </Link>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
