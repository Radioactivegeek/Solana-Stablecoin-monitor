"use client";

import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

interface ChartPoint {
  captured_at: string | null;
  dex_price_usd: number | null;
  score: number | null;
  status: string;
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

function ChartTooltip({ active, payload, label }: {
  active?: boolean;
  payload?: Array<{ value: number | null; name: string }>;
  label?: string;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div className="chart-tooltip">
      <p>{label ? tickTime(label) : "Observation"} UTC</p>
      {payload.map((item) => (
        <div key={item.name} className="chart-tooltip-line">
          <span>{item.name}</span>
          <strong>{item.value === null ? "Unavailable" : item.name === "Price" ? `$${item.value.toFixed(6)}` : item.value.toFixed(1)}</strong>
        </div>
      ))}
    </div>
  );
}

export function PriceCharts({ history }: { history: ChartPoint[] }) {
  const points = history.filter((point) => point.captured_at !== null);
  return (
    <div className="chart-grid">
      <section className="panel chart-panel" aria-labelledby="price-history-heading">
        <div className="panel-heading">
          <div>
            <h2 id="price-history-heading">Price vs $1.00 peg</h2>
            <p>Observed DEX price · last 7 days, up to 500 points</p>
          </div>
        </div>
        {points.length === 0 ? (
          <div className="chart-empty">Price history is unavailable for this period.</div>
        ) : (
          <div className="chart-wrap">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={points} margin={{ top: 12, right: 12, bottom: 4, left: 0 }}>
                <CartesianGrid stroke="var(--line-subtle)" strokeDasharray="3 5" vertical={false} />
                <XAxis dataKey="captured_at" tickFormatter={tickTime} minTickGap={44} />
                <YAxis domain={["auto", "auto"]} width={78} tickFormatter={(value: number) => `$${value.toFixed(4)}`} />
                <Tooltip content={<ChartTooltip />} />
                <ReferenceLine y={1} stroke="var(--accent)" strokeDasharray="4 4" label={{ value: "$1.000", fill: "var(--accent)", fontSize: 11 }} />
                <ReferenceLine y={0.997} stroke="var(--watch)" strokeDasharray="2 5" />
                <ReferenceLine y={1.003} stroke="var(--watch)" strokeDasharray="2 5" />
                <ReferenceLine y={0.9925} stroke="var(--warning)" strokeDasharray="3 5" />
                <ReferenceLine y={1.0075} stroke="var(--warning)" strokeDasharray="3 5" />
                <Line type="monotone" dataKey="dex_price_usd" name="Price" stroke="var(--chart-line)" strokeWidth={2} dot={false} activeDot={{ r: 4 }} connectNulls={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
        <div className="chart-legend" aria-label="Reference lines">
          <span><i className="legend-peg" /> Peg</span>
          <span><i className="legend-watch" /> Watch ±0.30%</span>
          <span><i className="legend-warning" /> Warning ±0.75%</span>
        </div>
        {points.length > 0 ? (
          <details className="chart-data-details">
            <summary>View price history data table ({points.length} observations)</summary>
            <div className="table-scroll">
              <table className="data-table">
                <caption>Observed DEX prices and recorded scores for this chart.</caption>
                <thead><tr><th scope="col">Captured at · UTC</th><th scope="col">DEX price · USD</th><th scope="col">Score</th><th scope="col">Status</th></tr></thead>
                <tbody>
                  {points.map((point, index) => (
                    <tr key={`${point.captured_at}-${index}`}>
                      <td>{point.captured_at ? `${tickTime(point.captured_at)} UTC` : "Unavailable"}</td>
                      <td className="tabular-nums">{point.dex_price_usd === null ? "Unavailable" : `$${point.dex_price_usd.toFixed(6)}`}</td>
                      <td className="tabular-nums">{point.score === null ? "Unavailable" : `${point.score.toFixed(1)} / 100`}</td>
                      <td>{point.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        ) : null}
      </section>

      <section className="panel chart-panel" aria-labelledby="score-history-heading">
        <div className="panel-heading">
          <div>
            <h2 id="score-history-heading">Peg-health score</h2>
            <p>Historical score · null observations remain gaps</p>
          </div>
        </div>
        {points.length === 0 ? (
          <div className="chart-empty">Score history is unavailable for this period.</div>
        ) : (
          <div className="chart-wrap">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={points} margin={{ top: 12, right: 12, bottom: 4, left: 0 }}>
                <CartesianGrid stroke="var(--line-subtle)" strokeDasharray="3 5" vertical={false} />
                <XAxis dataKey="captured_at" tickFormatter={tickTime} minTickGap={44} />
                <YAxis domain={[0, 100]} width={42} />
                <Tooltip content={<ChartTooltip />} />
                <ReferenceLine y={90} stroke="var(--line)" strokeDasharray="3 5" />
                <ReferenceLine y={75} stroke="var(--line)" strokeDasharray="3 5" />
                <Line type="monotone" dataKey="score" name="Score" stroke="var(--accent)" strokeWidth={2} dot={false} activeDot={{ r: 4 }} connectNulls={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
        <div className="chart-legend">
          <span><i className="legend-peg" /> 0–100 health score</span>
          <span>Higher is healthier</span>
        </div>
        {points.length > 0 ? (
          <details className="chart-data-details">
            <summary>View score history data table ({points.length} observations)</summary>
            <div className="table-scroll">
              <table className="data-table">
                <caption>Recorded peg-health scores and statuses for this chart.</caption>
                <thead><tr><th scope="col">Captured at · UTC</th><th scope="col">Score</th><th scope="col">Status</th></tr></thead>
                <tbody>
                  {points.map((point, index) => (
                    <tr key={`${point.captured_at}-${index}`}>
                      <td>{point.captured_at ? `${tickTime(point.captured_at)} UTC` : "Unavailable"}</td>
                      <td className="tabular-nums">{point.score === null ? "Unavailable" : `${point.score.toFixed(1)} / 100`}</td>
                      <td>{point.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        ) : null}
      </section>
    </div>
  );
}
