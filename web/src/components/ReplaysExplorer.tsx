"use client";

import { useEffect, useMemo, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AlertTriangle, BarChart3, Clock3, Database, RefreshCw } from "lucide-react";
import { StatusBadge } from "@/components/StatusBadge";
import type { HealthStatus } from "@/lib/data";
import { formatDateTime, formatPercent, formatUsd } from "@/lib/format";

interface ReplayPoint {
  captured_at: string;
  open_usd: number | null;
  high_usd: number | null;
  low_usd: number | null;
  close_usd: number | null;
  volume_usd: number | null;
  peg_health_score: number | null;
  status: HealthStatus;
  signal_scores_json: Record<string, unknown>;
}

interface ReplayAlert {
  triggered_at: string;
  status: HealthStatus;
  previous_status: string | null;
  peg_health_score: number | null;
  trigger_reason: string;
  consecutive_breaches: number;
  escalation_override: boolean;
}

interface ReplayEpisode {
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

interface ReplayDocument {
  generated_at: string | null;
  methodology_version: string;
  replays: ReplayEpisode[];
  attribution: string;
}

function tickTime(value: string) {
  return new Date(value).toLocaleString("en-GB", {
    timeZone: "UTC",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function PriceTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: Array<{ value: number | null; name: string }>;
  label?: string;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div className="chart-tooltip">
      <p>{label ? `${tickTime(label)} UTC` : "Observation"}</p>
      {payload.map((item) => (
        <div className="chart-tooltip-line" key={item.name}>
          <span>{item.name}</span>
          <strong>{item.value === null ? "Unavailable" : formatUsd(item.value, 6)}</strong>
        </div>
      ))}
    </div>
  );
}

function ScoreTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: Array<{ value: number | null; name: string }>;
  label?: string;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div className="chart-tooltip">
      <p>{label ? `${tickTime(label)} UTC` : "Observation"}</p>
      <div className="chart-tooltip-line">
        <span>Peg-health score</span>
        <strong>{payload[0].value === null ? "Unavailable" : `${payload[0].value.toFixed(1)} / 100`}</strong>
      </div>
    </div>
  );
}

export function ReplaysExplorer() {
  const [document, setDocument] = useState<ReplayDocument | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let active = true;
    fetch("/api/replays", { cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error("Replay data unavailable");
        return response.json() as Promise<ReplayDocument>;
      })
      .then((payload) => {
        if (!active) return;
        setDocument(payload);
        setSelectedId(payload.replays[0]?.id ?? null);
      })
      .catch(() => {
        if (active) setError(true);
      });
    return () => {
      active = false;
    };
  }, []);

  const selected = useMemo(
    () => document?.replays.find((replay) => replay.id === selectedId) ?? null,
    [document, selectedId],
  );
  const prices = selected?.points.flatMap((point) =>
    [point.open_usd, point.high_usd, point.low_usd, point.close_usd]
      .filter((value): value is number => value !== null && Number.isFinite(value)),
  ) ?? [];
  const priceDomain: [number, number] = [
    Math.min(0.985, ...prices),
    Math.max(1.015, ...prices),
  ];
  const hasScores = selected?.points.some((point) => point.peg_health_score !== null) ?? false;
  const methodologyVersion = selected?.points[0]?.signal_scores_json.methodology_version;
  const mechanismLesson = selected
    ? selected.mechanism_lesson ?? (
      selected.data_scope.includes("OHLCV")
        ? {
            title: "Potential CLMM Liquidity Gap / Thin-Pool Volatility",
            explanation: "Observed hourly price displacement can be consistent with thin-pool volatility or an AMM liquidity gap. The mechanism is a hypothesis, not a finding.",
            evidence_limit: "This episode contains CoinGecko OHLCV only; reserves, CLMM tick state, and executable exit depth are not observed. Required pool evidence is missing, so the composite score and status remain Unknown.",
          }
        : selected.active_signals.includes("pool_skew") && selected.active_signals.includes("price_deviation")
          ? {
              title: "Stable-Pool Skew & Peg-Price Divergence",
              explanation: "The stored capture includes stable-pool reserve-skew and DEX price-deviation observations. Review collateral marks and liquidation exit assumptions against both signals.",
              evidence_limit: "Pyth Oracle Health is unavailable in this capture, so Oracle-Lag Borrow Arbitrage cannot be confirmed. This is a risk case study, not evidence of an exploit or smart-contract defect.",
            }
          : {
              title: "Observed Signals & Evidence Limits",
              explanation: "Review the recorded signal set as a potential economic stress pattern, not as proof of protocol failure.",
              evidence_limit: "Only listed active signals were observed; unavailable signals remain unknown and are not inferred.",
            }
    )
    : null;

  return (
    <div className="replays-shell">
      {error ? (
        <div className="panel replay-empty" role="alert">
          <AlertTriangle size={19} aria-hidden="true" />
          <div><strong>Replay data could not be loaded</strong><p>The generated dataset is unavailable right now.</p></div>
        </div>
      ) : !document ? (
        <div className="panel replay-empty" role="status">
          <RefreshCw size={17} aria-hidden="true" />
          <span>Loading generated replay cases…</span>
        </div>
      ) : document.replays.length === 0 ? (
        <div className="panel replay-empty">
          <Database size={19} aria-hidden="true" />
          <div>
            <strong>No replay episodes have been generated</strong>
            <p>Historical cases appear here only after attributable Solana observations are available.</p>
          </div>
        </div>
      ) : (
        <>
          <section className="replay-selector" aria-label="Historical replay episodes">
            {document.replays.map((replay) => (
              <button
                type="button"
                className={`replay-option ${replay.id === selectedId ? "replay-option-selected" : ""}`}
                key={replay.id}
                onClick={() => setSelectedId(replay.id)}
                aria-pressed={replay.id === selectedId}
              >
                <span className="replay-option-top">
                  <strong>{replay.asset_symbol}</strong>
                  <span>{replay.total_alerts_fired} alert{replay.total_alerts_fired === 1 ? "" : "s"}</span>
                </span>
                <span className="replay-option-window">{formatDateTime(replay.window_start)} — {formatDateTime(replay.window_end)}</span>
                <span className="replay-option-meta">
                  <span>
                    Max deviation {formatPercent(replay.peak_peg_deviation_pct)}
                    <br />
                    Lowest score {replay.lowest_peg_health_score === null
                      ? "—"
                      : replay.lowest_peg_health_score.toFixed(1)}
                  </span>
                  <span>{replay.data_scope}</span>
                </span>
              </button>
            ))}
          </section>

          {selected ? (
            <>
              <header className="replay-detail-heading">
                <div>
                  <p className="page-kicker">{selected.source}</p>
                  <h2>{selected.asset_symbol} · {selected.asset_name}</h2>
                  <p>{formatDateTime(selected.window_start)} through {formatDateTime(selected.window_end)}</p>
                </div>
                <span className="replay-scope-badge">{selected.data_scope}</span>
              </header>

              {mechanismLesson ? (
                <section className="panel replay-mechanism-panel" aria-labelledby="replay-mechanism-heading">
                  <h3 id="replay-mechanism-heading">Mechanism &amp; Exploit-Logic Lesson · {mechanismLesson.title}</h3>
                  <p>{mechanismLesson.explanation}</p>
                  <p className="replay-mechanism-limit">{mechanismLesson.evidence_limit}</p>
                </section>
              ) : null}

              <section className="replay-metric-strip" aria-label="Replay audit metrics">
                <div><span className="field-label">Peak peg deviation</span><strong className="tabular-nums">{formatPercent(selected.peak_peg_deviation_pct, 4)}</strong></div>
                <div><span className="field-label">Lowest health score</span><strong className="tabular-nums">{selected.lowest_peg_health_score === null ? "—" : `${selected.lowest_peg_health_score.toFixed(1)} / 100`}</strong></div>
                <div><span className="field-label">Alerts eligible</span><strong className="tabular-nums">{selected.total_alerts_fired}</strong></div>
                <div><span className="field-label">Interval coverage</span><strong className="tabular-nums">{selected.coverage.coverage_pct.toFixed(1)}%</strong><small>{selected.coverage.observed_points} / {selected.coverage.expected_points} expected points</small></div>
              </section>

              <section className="chart-grid replay-chart-grid">
                <section className="panel chart-panel" aria-labelledby="replay-price-heading">
                  <div className="panel-heading">
                    <div><h3 id="replay-price-heading">Historical DEX price vs $1.00 peg</h3><p>Observed hourly close · reference bands show methodology thresholds</p></div>
                  </div>
                  <div className="chart-wrap">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={selected.points} margin={{ top: 12, right: 12, bottom: 4, left: 0 }}>
                        <CartesianGrid stroke="var(--line-subtle)" strokeDasharray="3 5" vertical={false} />
                        <XAxis dataKey="captured_at" tickFormatter={tickTime} minTickGap={44} />
                        <YAxis domain={priceDomain} width={78} tickFormatter={(value: number) => `$${value.toFixed(3)}`} />
                        <Tooltip content={<PriceTooltip />} />
                        <ReferenceArea y1={0.997} y2={1.003} fill="var(--watch)" fillOpacity={0.08} />
                        <ReferenceArea y1={0.9925} y2={0.997} fill="var(--warning)" fillOpacity={0.08} />
                        <ReferenceArea y1={1.003} y2={1.0075} fill="var(--warning)" fillOpacity={0.08} />
                        <ReferenceArea y1={priceDomain[0]} y2={0.985} fill="var(--critical)" fillOpacity={0.1} />
                        <ReferenceArea y1={1.015} y2={priceDomain[1]} fill="var(--critical)" fillOpacity={0.1} />
                        <ReferenceLine y={1} stroke="var(--accent)" strokeDasharray="4 4" label={{ value: "$1.000", fill: "var(--accent)", fontSize: 10 }} />
                        <ReferenceLine y={0.997} stroke="var(--watch)" strokeDasharray="2 5" />
                        <ReferenceLine y={1.003} stroke="var(--watch)" strokeDasharray="2 5" />
                        <ReferenceLine y={0.9925} stroke="var(--warning)" strokeDasharray="3 5" />
                        <ReferenceLine y={1.0075} stroke="var(--warning)" strokeDasharray="3 5" />
                        <ReferenceLine y={0.985} stroke="var(--critical)" strokeDasharray="3 5" />
                        <ReferenceLine y={1.015} stroke="var(--critical)" strokeDasharray="3 5" />
                        {selected.alerts.map((alert) => (
                          <ReferenceLine
                            key={`${alert.triggered_at}-${alert.status}`}
                            x={alert.triggered_at}
                            stroke="var(--critical)"
                            strokeDasharray="4 3"
                            label={{ value: alert.status, fill: "var(--critical)", fontSize: 10, position: "insideTop" }}
                          />
                        ))}
                        <Line type="monotone" dataKey="close_usd" name="Hourly close" stroke="var(--chart-line)" strokeWidth={2} dot={false} connectNulls={false} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                  <details className="chart-data-details">
                    <summary>View hourly price data table ({selected.points.length} observations)</summary>
                    <div className="table-scroll">
                      <table className="data-table">
                        <caption>Observed hourly OHLCV values and replayed status for this episode.</caption>
                        <thead><tr><th scope="col">Captured at · UTC</th><th scope="col">Open · USD</th><th scope="col">High · USD</th><th scope="col">Low · USD</th><th scope="col">Close · USD</th><th scope="col">Volume · USD</th><th scope="col">Status</th></tr></thead>
                        <tbody>
                          {selected.points.map((point) => (
                            <tr key={point.captured_at}>
                              <td>{formatDateTime(point.captured_at)}</td>
                              <td className="tabular-nums">{formatUsd(point.open_usd, 6)}</td>
                              <td className="tabular-nums">{formatUsd(point.high_usd, 6)}</td>
                              <td className="tabular-nums">{formatUsd(point.low_usd, 6)}</td>
                              <td className="tabular-nums">{formatUsd(point.close_usd, 6)}</td>
                              <td className="tabular-nums">{formatUsd(point.volume_usd, 0)}</td>
                              <td>{point.status}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </details>
                  <div className="chart-legend">
                    <span><i className="legend-peg" />Peg $1.00</span>
                    <span><i className="legend-watch" />Watch ±0.30%</span>
                    <span><i className="legend-warning" />Warning ±0.75%</span>
                    <span><i className="legend-critical" />Critical ±1.50%</span>
                  </div>
                </section>

                <section className="panel chart-panel" aria-labelledby="replay-score-heading">
                  <div className="panel-heading">
                    <div><h3 id="replay-score-heading">Replayed peg-health score</h3><p>Production scoring rules · methodology {typeof methodologyVersion === "string" ? methodologyVersion : document.methodology_version}</p></div>
                  </div>
                  {hasScores ? (
                    <div className="chart-wrap">
                      <ResponsiveContainer width="100%" height="100%">
                        <LineChart data={selected.points} margin={{ top: 12, right: 12, bottom: 4, left: 0 }}>
                          <CartesianGrid stroke="var(--line-subtle)" strokeDasharray="3 5" vertical={false} />
                          <XAxis dataKey="captured_at" tickFormatter={tickTime} minTickGap={44} />
                          <YAxis domain={[0, 100]} width={42} />
                          <Tooltip content={<ScoreTooltip />} />
                          <ReferenceLine y={90} stroke="var(--line)" strokeDasharray="3 5" />
                          <ReferenceLine y={75} stroke="var(--line)" strokeDasharray="3 5" />
                          <Line type="monotone" dataKey="peg_health_score" name="Score" stroke="var(--accent)" strokeWidth={2} dot={false} connectNulls={false} />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <div className="chart-empty replay-score-empty">
                      No numeric score is available for this replay. Required core evidence is missing; Unknown is preserved instead of manufacturing a score.
                    </div>
                  )}
                  <details className="chart-data-details">
                    <summary>View replayed score data table ({selected.points.length} observations)</summary>
                    <div className="table-scroll">
                      <table className="data-table">
                        <caption>Recorded score values and statuses for this replay episode.</caption>
                        <thead><tr><th scope="col">Captured at · UTC</th><th scope="col">Score</th><th scope="col">Status</th></tr></thead>
                        <tbody>
                          {selected.points.map((point) => (
                            <tr key={point.captured_at}>
                              <td>{formatDateTime(point.captured_at)}</td>
                              <td className="tabular-nums">{point.peg_health_score === null ? "Unavailable" : `${point.peg_health_score.toFixed(1)} / 100`}</td>
                              <td>{point.status}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </details>
                  <div className="chart-legend"><span>Higher is healthier</span><span>Unavailable readings remain gaps</span></div>
                </section>
              </section>

              <section className="section-block" aria-labelledby="replay-alerts-heading">
                <div className="section-heading">
                  <div><h2 id="replay-alerts-heading">Alert firing log</h2><p>Replay eligibility decisions using two-reading persistence and cooldown rules.</p></div>
                  <span className="section-side-note">{selected.alerts.length} alert marker{selected.alerts.length === 1 ? "" : "s"}</span>
                </div>
                <div className="panel table-panel">
                  {selected.alerts.length === 0 ? (
                    <div className="empty-state">
                      <Clock3 size={18} aria-hidden="true" />
                      <p>No Warning or Critical replay alert met the persistence rules in this window.</p>
                    </div>
                  ) : (
                    <div className="table-scroll">
                      <table className="data-table replay-alert-table">
                        <thead><tr><th scope="col">Timestamp · UTC</th><th scope="col">Transition</th><th scope="col">Score</th><th scope="col">Triggering reason</th></tr></thead>
                        <tbody>
                          {selected.alerts.map((alert) => (
                            <tr key={`${alert.triggered_at}-${alert.status}`}>
                              <td className="tabular-nums">{formatDateTime(alert.triggered_at)}</td>
                              <td>{alert.previous_status ?? "—"} → <StatusBadge status={alert.status} /></td>
                              <td className="tabular-nums">{alert.peg_health_score === null ? "—" : `${alert.peg_health_score.toFixed(1)} / 100`}</td>
                              <td>{alert.trigger_reason}{alert.escalation_override ? " · cooldown escalation" : ""}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              </section>

              <section className="panel replay-scope-panel" aria-labelledby="replay-scope-heading">
                <div className="replay-scope-icon"><BarChart3 size={17} aria-hidden="true" /></div>
                <div>
                  <h2 id="replay-scope-heading">Replay scope & limitations</h2>
                  <p>{selected.signal_coverage_note}</p>
                  <p><strong>Observed at least once:</strong> {selected.active_signals.length
                    ? selected.active_signals.map((name) => name.replaceAll("_", " ")).join(", ")
                    : "none"}.</p>
                  <p><strong>Unavailable for some or all readings:</strong> {selected.unavailable_signals.length
                    ? selected.unavailable_signals.map((name) => name.replaceAll("_", " ")).join(", ")
                    : "none"}.</p>
                  <p>Alert markers represent replayed eligibility only; no alert was delivered. This is not a forecast or independently labelled event study.</p>
                  <ul>{selected.caveats.map((caveat) => <li key={caveat}>{caveat}</li>)}</ul>
                </div>
              </section>
            </>
          ) : null}
          <p className="attribution-line">{document.attribution} <span>·</span> Generated at {formatDateTime(document.generated_at)}</p>
        </>
      )}
    </div>
  );
}
