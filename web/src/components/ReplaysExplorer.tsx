"use client";

import { useMemo, useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  ReferenceArea,
  ReferenceDot,
  ReferenceLine,
  XAxis,
  YAxis,
} from "recharts";
import { Clock3, Database } from "lucide-react";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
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
import type { HealthStatus } from "@/lib/data";
import { formatDateTime, formatPercent, formatShortDate, formatUsd, formatUtcTick } from "@/lib/format";

export interface ReplayPoint {
  captured_at: string;
  open_usd: number | null;
  high_usd: number | null;
  low_usd: number | null;
  close_usd: number | null;
  volume_usd: number | null;
  peg_health_score: number | null;
  status: HealthStatus;
  signal_scores_json: Record<string, unknown>;
  protocol_parameters?: Record<string, unknown>;
}

export interface ReplayAlert {
  triggered_at: string;
  status: HealthStatus;
  previous_status: string | null;
  peg_health_score: number | null;
  trigger_reason: string;
  consecutive_breaches: number;
  escalation_override: boolean;
  suggested_max_ltv_pct?: number | null;
  recommended_supply_cap_usd?: number | null;
}

export interface ReplayEpisode {
  id: string;
  asset_symbol: string;
  asset_name: string;
  source: string;
  pool_address: string | null;
  dex_name: string | null;
  data_scope: string;
  window_start: string;
  window_end: string;
  peak_peg_deviation_pct: number | null;
  lowest_peg_health_score: number | null;
  first_watch_at: string | null;
  first_warning_at: string | null;
  first_critical_at: string | null;
  total_alerts_fired: number;
  coverage: {
    observed_points: number;
    expected_points: number;
    expected_interval_minutes: number;
    coverage_pct: number;
  };
  active_signals: string[];
  unavailable_signals: string[];
  signal_coverage_note: string;
  mechanism_lesson?: {
    title: string;
    explanation: string;
    evidence_limit: string;
  };
  points: ReplayPoint[];
  alerts: ReplayAlert[];
  caveats: string[];
}

export interface ReplayDocument {
  generated_at: string | null;
  methodology_version: string;
  replays: ReplayEpisode[];
  attribution: string;
}

const replayChartConfig: ChartConfig = {
  close_usd: {
    label: "Close Price",
    color: "#2E5CB8",
  },
};

function formatShortWindow(start: string, end: string): string {
  return `${formatShortDate(start)}–${formatShortDate(end)}`;
}

export function ReplaysExplorer({ initialDocument }: { initialDocument: ReplayDocument }) {
  const [selectedId, setSelectedId] = useState<string | null>(
    initialDocument.replays[0]?.id ?? null,
  );

  const selected = useMemo(
    () => initialDocument.replays.find((replay) => replay.id === selectedId) ?? initialDocument.replays[0] ?? null,
    [initialDocument, selectedId],
  );

  const prices = selected?.points.flatMap((point) =>
    [point.open_usd, point.high_usd, point.low_usd, point.close_usd]
      .filter((value): value is number => value !== null && Number.isFinite(value)),
  ) ?? [];

  const priceBounds = prices.length
    ? { min: Math.min(...prices), max: Math.max(...prices) }
    : { min: 1, max: 1 };
  const pricePadding = Math.max((priceBounds.max - priceBounds.min) * 0.15, 0.0015);
  const priceDomain: [number, number] = [
    Math.min(priceBounds.min, 1) - pricePadding,
    Math.max(priceBounds.max, 1) + pricePadding,
  ];
  const domainSpan = priceDomain[1] - priceDomain[0];

  const zoneBands = (
    [
      { key: "watch", y1: 0.9975, y2: 1.0025, fill: "#F3A257", opacity: 0.08, label: null, labelPosition: "insideTopLeft" },
      { key: "warning-lower", y1: 0.994, y2: 0.9975, fill: "#BB7125", opacity: 0.1, label: "Warning", labelPosition: "insideTopLeft" },
      { key: "warning-upper", y1: 1.0025, y2: 1.006, fill: "#BB7125", opacity: 0.1, label: "Warning", labelPosition: "insideBottomLeft" },
      { key: "critical-lower", y1: priceDomain[0], y2: 0.9875, fill: "#F87171", opacity: 0.1, label: "Critical", labelPosition: "insideTopLeft" },
      { key: "critical-upper", y1: 1.0125, y2: priceDomain[1], fill: "#F87171", opacity: 0.1, label: "Critical", labelPosition: "insideBottomLeft" },
    ] as const
  )
    .map((band) => ({
      ...band,
      y1: Math.max(band.y1, priceDomain[0]),
      y2: Math.min(band.y2, priceDomain[1]),
    }))
    .filter((band) => band.y2 > band.y1 && band.y2 >= priceBounds.min && band.y1 <= priceBounds.max);

  const transitionDots = useMemo(() => {
    if (!selected) return [];
    const statusByTime = new Map<number, HealthStatus>();
    for (const alert of selected.alerts) {
      statusByTime.set(new Date(alert.triggered_at).getTime(), alert.status);
    }
    return selected.points.flatMap((point) => {
      const status = statusByTime.get(new Date(point.captured_at).getTime());
      if (!status || point.close_usd === null || !Number.isFinite(point.close_usd)) return [];
      return [
        {
          key: `${point.captured_at}-${status}`,
          x: point.captured_at,
          y: point.close_usd,
          color:
            status === "Critical"
              ? "#F87171"
              : status === "Warning"
                ? "#BB7125"
                : "#F3A257",
        },
      ];
    });
  }, [selected]);

  const takeaway = selected
    ? selected.mechanism_lesson ?? (
        selected.data_scope.includes("OHLCV")
          ? {
              title: "Thin-Pool Volatility / CLMM Liquidity Gap",
              explanation:
                "Hourly price displacement reflects thin-pool volatility or an AMM liquidity gap rather than verified multi-pool insolvency.",
              evidence_limit:
                "This replay contains CoinGecko OHLCV plus verified pool reserve; liquidity contraction and holder concentration are unavailable and renormalized.",
            }
          : selected.active_signals.includes("exit_depth") && selected.active_signals.includes("peg_stability")
            ? {
                title: "Peg Stress & Exit-Depth Compression",
                explanation:
                  "Observed peg displacement and exit depth combine to show how liquidation capacity shrinks during a stress window.",
                evidence_limit:
                  "Liquidity contraction and holder concentration were unavailable in this capture and are renormalized.",
              }
            : {
                title: "Observed Pillar Stress Summary",
                explanation:
                  "Recorded pillars capture localized peg pressure during the replay window without inferring missing inputs.",
                evidence_limit:
                  "Only listed active pillars were observed; unavailable pillars remain unscored.",
              }
      )
    : null;

  const worstPoint = useMemo(() => {
    if (!selected || selected.points.length === 0) return null;
    const scored = selected.points.filter(
      (point) => typeof point.peg_health_score === "number",
    );
    if (scored.length === 0) return selected.points[selected.points.length - 1];
    return scored.reduce((lowest, point) =>
      (point.peg_health_score ?? 100) <= (lowest.peg_health_score ?? 100) ? point : lowest,
    );
  }, [selected]);
  const worstParameters = worstPoint?.protocol_parameters ?? {};

  if (initialDocument.replays.length === 0) {
    return (
      <Card className="replay-empty">
        <Database size={19} aria-hidden="true" />
        <div>
          <strong>No replay episodes available</strong>
          <p>Historical cases appear here after attributable Solana observations are recorded.</p>
        </div>
      </Card>
    );
  }

  return (
    <div className="replays-shell">
      <div className="replay-pill-strip" role="tablist" aria-label="Historical replay episodes">
        {initialDocument.replays.map((replay) => {
          const isSelected = replay.id === selected?.id;
          return (
            <Button
              key={replay.id}
              type="button"
              role="tab"
              aria-selected={isSelected}
              variant={isSelected ? "default" : "outline"}
              size="pill"
              onClick={() => setSelectedId(replay.id)}
              className="gap-2"
            >
              <strong>{replay.asset_symbol}</strong>
              <span className="opacity-80">{formatShortWindow(replay.window_start, replay.window_end)}</span>
              <Badge variant="outline" className="px-1.5 py-0 font-mono text-[10px] border-current/25">
                {replay.total_alerts_fired} alert{replay.total_alerts_fired === 1 ? "" : "s"}
              </Badge>
            </Button>
          );
        })}
      </div>

      {selected ? (
        <>
          <section className="replay-kpi-row" aria-label="Replay summary metrics">
            <Card className="p-4 gap-1.5">
              <span className="kpi-label">Peak Deviation</span>
              <strong className="kpi-value font-mono tabular-nums">
                {formatPercent(selected.peak_peg_deviation_pct, 2)}
              </strong>
              <span className="kpi-footnote">{selected.asset_symbol} · {selected.dex_name ?? selected.source}</span>
            </Card>
            <Card className="p-4 gap-1.5">
              <span className="kpi-label">Lowest Score</span>
              <strong className="kpi-value font-mono tabular-nums">
                {selected.lowest_peg_health_score === null
                  ? "—"
                  : `${selected.lowest_peg_health_score.toFixed(1)}`}
                {selected.lowest_peg_health_score !== null ? <small> / 100</small> : null}
              </strong>
              <span className="kpi-footnote">{selected.data_scope}</span>
            </Card>
            <Card className="p-4 gap-1.5">
              <span className="kpi-label">Alerts Fired</span>
              <strong className="kpi-value font-mono tabular-nums">{selected.total_alerts_fired}</strong>
              <span className="kpi-footnote font-mono">
                {selected.coverage.observed_points}/{selected.coverage.expected_points} points ({selected.coverage.coverage_pct.toFixed(0)}% coverage)
              </span>
            </Card>
          </section>

          <Card className="p-4 sm:p-5 gap-3 min-w-0" aria-labelledby="replay-price-heading">
            <div className="panel-heading">
              <div>
                <h2 id="replay-price-heading">
                  {selected.asset_symbol} DEX Price vs $1.00 Peg
                </h2>
                <p>
                  {formatDateTime(selected.window_start)} — {formatDateTime(selected.window_end)} · threshold bands show Watch, Warning, and Critical zones
                </p>
              </div>
            </div>
            <ChartContainer config={replayChartConfig} height={290}>
              <ComposedChart data={selected.points} margin={{ top: 14, right: 14, bottom: 4, left: 0 }}>
                <defs>
                  <linearGradient id="replayAreaGradient" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#2E5CB8" stopOpacity={0.34} />
                    <stop offset="95%" stopColor="#2E5CB8" stopOpacity={0.0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="#1E2433" strokeDasharray="3 5" vertical={false} />
                <XAxis dataKey="captured_at" tickFormatter={formatUtcTick} minTickGap={48} />
                <YAxis domain={priceDomain} width={76} tickFormatter={(value: number) => `$${value.toFixed(3)}`} />
                <ChartTooltip
                  content={
                    <ChartTooltipContent
                      labelFormatter={(label) =>
                        label ? `${formatUtcTick(String(label))} UTC` : "Observation"
                      }
                      valueFormatter={(value) =>
                        typeof value === "number" ? formatUsd(value, 6) : "Unavailable"
                      }
                    />
                  }
                />
                {zoneBands.map((band) => (
                  <ReferenceArea
                    key={band.key}
                    y1={band.y1}
                    y2={band.y2}
                    fill={band.fill}
                    fillOpacity={band.opacity}
                    stroke="none"
                    ifOverflow="hidden"
                    label={
                      band.label && band.y2 - band.y1 >= domainSpan * 0.05
                        ? { value: band.label, position: band.labelPosition, fill: band.fill, fontSize: 10 }
                        : undefined
                    }
                  />
                ))}
                <ReferenceLine y={1} stroke="#2E5CB8" strokeDasharray="4 4" label={{ value: "$1.000", fill: "#2E5CB8", fontSize: 10 }} />
                {transitionDots.map((dot) => (
                  <ReferenceDot
                    key={dot.key}
                    x={dot.x}
                    y={dot.y}
                    r={4}
                    fill={dot.color}
                    stroke="#12161F"
                    strokeWidth={1.5}
                    ifOverflow="hidden"
                  />
                ))}
                <Area
                  type="monotone"
                  dataKey="close_usd"
                  name="Close Price"
                  stroke="#2E5CB8"
                  strokeWidth={2}
                  fill="url(#replayAreaGradient)"
                  dot={false}
                  connectNulls={false}
                  isAnimationActive={false}
                />
              </ComposedChart>
            </ChartContainer>
            <div className="chart-legend">
              <span><i className="legend-peg" />Peg $1.00</span>
              <span><i className="legend-watch" />Watch ±0.25%</span>
              <span><i className="legend-warning" />Warning ±0.60%</span>
              <span><i className="legend-critical" />Critical ±1.25%</span>
            </div>
          </Card>

          {takeaway ? (
            <Card className="replay-takeaway-box" aria-labelledby="replay-takeaway-heading">
              <h3 id="replay-takeaway-heading">Exploit-Logic Takeaway · {takeaway.title}</h3>
              <p>
                {takeaway.explanation} {takeaway.evidence_limit}
              </p>
            </Card>
          ) : null}

          <section className="section-block" aria-labelledby="replay-alerts-heading">
            <div className="section-heading">
              <div>
                <h2 id="replay-alerts-heading">Replayed Alert Triggers</h2>
                <p>Transitions meeting two-reading persistence and cooldown rules.</p>
              </div>
              <span className="section-side-note font-mono">{selected.alerts.length} fired</span>
            </div>
            <Card className="overflow-hidden">
              {selected.alerts.length === 0 ? (
                <div className="empty-state">
                  <Clock3 size={17} aria-hidden="true" />
                  <p>No Warning or Critical alert met persistence thresholds in this episode.</p>
                </div>
              ) : (
                <CardContent className="p-0">
                  <Table className="replay-alert-table">
                    <TableHeader>
                      <TableRow className="hover:bg-transparent">
                        <TableHead>Time UTC</TableHead>
                        <TableHead>Transition</TableHead>
                        <TableHead>Score</TableHead>
                        <TableHead>Reason</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {selected.alerts.map((alert) => (
                        <TableRow key={`${alert.triggered_at}-${alert.status}`}>
                          <TableCell className="font-mono tabular-nums">{formatDateTime(alert.triggered_at)}</TableCell>
                          <TableCell>
                            {alert.previous_status && alert.previous_status !== alert.status
                              ? alert.previous_status
                              : "Normal"}
                            {" → "}
                            <StatusBadge status={alert.status} />
                          </TableCell>
                          <TableCell className="font-mono tabular-nums">
                            {alert.peg_health_score === null ? "—" : `${alert.peg_health_score.toFixed(1)} / 100`}
                          </TableCell>
                          <TableCell>{alert.trigger_reason}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </CardContent>
              )}
            </Card>
          </section>

          <section className="section-block" aria-labelledby="replay-parameters-heading">
            <div className="section-heading">
              <div>
                <h2 id="replay-parameters-heading">Simulated Parameter Guardrails</h2>
                <p>Lowest-score observation in this episode run through the v2.0 protocol parameter matrix.</p>
              </div>
            </div>
            <Card className="overflow-hidden">
              <CardContent className="p-0">
                <Table>
                  <TableHeader>
                    <TableRow className="hover:bg-transparent">
                      <TableHead>Risk Tier</TableHead>
                      <TableHead>Suggested Max LTV</TableHead>
                      <TableHead>Liquidation Threshold</TableHead>
                      <TableHead>Recommended Supply Cap</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    <TableRow>
                      <TableCell><StatusBadge status={(worstPoint?.status ?? "Unknown") as HealthStatus} /></TableCell>
                      <TableCell className="font-mono tabular-nums">
                        {worstParameters.suggested_max_ltv_pct === null || worstParameters.suggested_max_ltv_pct === undefined
                          ? "Pause"
                          : `${worstParameters.suggested_max_ltv_pct}%`}
                      </TableCell>
                      <TableCell className="font-mono tabular-nums">
                        {worstParameters.suggested_liquidation_threshold_pct === null || worstParameters.suggested_liquidation_threshold_pct === undefined
                          ? "—"
                          : `${worstParameters.suggested_liquidation_threshold_pct}%`}
                      </TableCell>
                      <TableCell className="font-mono tabular-nums">
                        {formatUsd((worstParameters.recommended_supply_cap_usd as number | null | undefined) ?? null, 0)}
                      </TableCell>
                    </TableRow>
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          </section>

          <Card className="p-0">
            <details className="replay-caveats-details">
              <summary>Methodological caveats &amp; hourly observation table ({selected.points.length} rows)</summary>
              <div className="replay-caveats-body">
                <p>{selected.signal_coverage_note}</p>
                <ul>
                  {selected.caveats.map((caveat) => (
                    <li key={caveat}>{caveat}</li>
                  ))}
                </ul>
                <Table>
                  <TableHeader>
                    <TableRow className="hover:bg-transparent">
                      <TableHead>Captured UTC</TableHead>
                      <TableHead>Close USD</TableHead>
                      <TableHead>Score</TableHead>
                      <TableHead>Status</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {selected.points.map((point) => (
                      <TableRow key={point.captured_at}>
                        <TableCell className="font-mono tabular-nums">{formatDateTime(point.captured_at)}</TableCell>
                        <TableCell className="font-mono tabular-nums">{formatUsd(point.close_usd, 6)}</TableCell>
                        <TableCell className="font-mono tabular-nums">
                          {point.peg_health_score === null ? "—" : point.peg_health_score.toFixed(1)}
                        </TableCell>
                        <TableCell>{point.status}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </details>
          </Card>
        </>
      ) : null}

      <p className="attribution-line">
        {initialDocument.attribution} <span>·</span> Methodology v{initialDocument.methodology_version}
      </p>
    </div>
  );
}
