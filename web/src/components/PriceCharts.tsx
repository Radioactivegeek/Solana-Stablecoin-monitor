"use client";

import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  XAxis,
  YAxis,
} from "recharts";
import { Card } from "@/components/ui/card";
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import {
  Table,
  TableBody,
  TableCaption,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatUtcTick } from "@/lib/format";

interface ChartPoint {
  captured_at: string | null;
  dex_price_usd: number | null;
  score: number | null;
  status: string;
}

const priceChartConfig: ChartConfig = {
  dex_price_usd: {
    label: "Price",
    color: "#2E5CB8",
  },
};

const scoreChartConfig: ChartConfig = {
  score: {
    label: "Score",
    color: "#2E5CB8",
  },
};

export function PriceCharts({ history }: { history: ChartPoint[] }) {
  const points = history.filter((point) => point.captured_at !== null);

  return (
    <div className="chart-grid">
      <Card className="p-4 sm:p-5 gap-3 min-w-0" aria-labelledby="price-history-heading">
        <div className="panel-heading">
          <div>
            <h2 id="price-history-heading">Price vs $1.00 peg</h2>
            <p>Observed DEX price · last 7 days, up to 500 points</p>
          </div>
        </div>
        {points.length === 0 ? (
          <div className="chart-empty">Price history is unavailable for this period.</div>
        ) : (
          <ChartContainer config={priceChartConfig} height={245}>
            <LineChart data={points} margin={{ top: 12, right: 12, bottom: 4, left: 0 }}>
              <CartesianGrid stroke="#1E2433" strokeDasharray="3 5" vertical={false} />
              <XAxis dataKey="captured_at" tickFormatter={formatUtcTick} minTickGap={44} />
              <YAxis
                domain={["auto", "auto"]}
                width={78}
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
                stroke="#2E5CB8"
                strokeDasharray="4 4"
                label={{ value: "$1.000", fill: "#2E5CB8", fontSize: 11 }}
              />
              <ReferenceLine y={0.997} stroke="#F3A257" strokeDasharray="2 5" />
              <ReferenceLine y={1.003} stroke="#F3A257" strokeDasharray="2 5" />
              <ReferenceLine y={0.9925} stroke="#BB7125" strokeDasharray="3 5" />
              <ReferenceLine y={1.0075} stroke="#BB7125" strokeDasharray="3 5" />
              <Line
                type="monotone"
                dataKey="dex_price_usd"
                name="Price"
                stroke="#2E5CB8"
                strokeWidth={2}
                dot={false}
                activeDot={{ r: 4 }}
                connectNulls={false}
                isAnimationActive={false}
              />
            </LineChart>
          </ChartContainer>
        )}
        <div className="chart-legend" aria-label="Reference lines">
          <span><i className="legend-peg" /> Peg</span>
          <span><i className="legend-watch" /> Watch ±0.30%</span>
          <span><i className="legend-warning" /> Warning ±0.75%</span>
        </div>
        {points.length > 0 ? (
          <details className="chart-data-details">
            <summary>View price history data table ({points.length} observations)</summary>
            <div className="max-h-[360px] overflow-auto">
              <Table>
                <TableCaption>Observed DEX prices and recorded scores for this chart.</TableCaption>
                <TableHeader>
                  <TableRow>
                    <TableHead>Captured at · UTC</TableHead>
                    <TableHead>DEX price · USD</TableHead>
                    <TableHead>Score</TableHead>
                    <TableHead>Status</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {points.map((point, index) => (
                    <TableRow key={`${point.captured_at}-${index}`}>
                      <TableCell className="font-mono tabular-nums">
                        {point.captured_at ? `${formatUtcTick(point.captured_at)} UTC` : "Unavailable"}
                      </TableCell>
                      <TableCell className="font-mono tabular-nums">
                        {point.dex_price_usd === null ? "Unavailable" : `$${point.dex_price_usd.toFixed(6)}`}
                      </TableCell>
                      <TableCell className="font-mono tabular-nums">
                        {point.score === null ? "Unavailable" : `${point.score.toFixed(1)} / 100`}
                      </TableCell>
                      <TableCell>{point.status}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </details>
        ) : null}
      </Card>

      <Card className="p-4 sm:p-5 gap-3 min-w-0" aria-labelledby="score-history-heading">
        <div className="panel-heading">
          <div>
            <h2 id="score-history-heading">Peg-health score</h2>
            <p>Historical score · null observations remain gaps</p>
          </div>
        </div>
        {points.length === 0 ? (
          <div className="chart-empty">Score history is unavailable for this period.</div>
        ) : (
          <ChartContainer config={scoreChartConfig} height={245}>
            <LineChart data={points} margin={{ top: 12, right: 12, bottom: 4, left: 0 }}>
              <CartesianGrid stroke="#1E2433" strokeDasharray="3 5" vertical={false} />
              <XAxis dataKey="captured_at" tickFormatter={formatUtcTick} minTickGap={44} />
              <YAxis domain={[0, 100]} width={42} />
              <ChartTooltip
                content={
                  <ChartTooltipContent
                    labelFormatter={(label) =>
                      label ? `${formatUtcTick(String(label))} UTC` : "Observation"
                    }
                    valueFormatter={(value) =>
                      typeof value === "number" ? value.toFixed(1) : "Unavailable"
                    }
                  />
                }
              />
              <ReferenceLine y={90} stroke="#1E2433" strokeDasharray="3 5" />
              <ReferenceLine y={75} stroke="#1E2433" strokeDasharray="3 5" />
              <Line
                type="monotone"
                dataKey="score"
                name="Score"
                stroke="#2E5CB8"
                strokeWidth={2}
                dot={false}
                activeDot={{ r: 4 }}
                connectNulls={false}
                isAnimationActive={false}
              />
            </LineChart>
          </ChartContainer>
        )}
        <div className="chart-legend">
          <span><i className="legend-peg" /> 0–100 health score</span>
          <span>Higher is healthier</span>
        </div>
        {points.length > 0 ? (
          <details className="chart-data-details">
            <summary>View score history data table ({points.length} observations)</summary>
            <div className="max-h-[360px] overflow-auto">
              <Table>
                <TableCaption>Recorded peg-health scores and statuses for this chart.</TableCaption>
                <TableHeader>
                  <TableRow>
                    <TableHead>Captured at · UTC</TableHead>
                    <TableHead>Score</TableHead>
                    <TableHead>Status</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {points.map((point, index) => (
                    <TableRow key={`${point.captured_at}-${index}`}>
                      <TableCell className="font-mono tabular-nums">
                        {point.captured_at ? `${formatUtcTick(point.captured_at)} UTC` : "Unavailable"}
                      </TableCell>
                      <TableCell className="font-mono tabular-nums">
                        {point.score === null ? "Unavailable" : `${point.score.toFixed(1)} / 100`}
                      </TableCell>
                      <TableCell>{point.status}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </details>
        ) : null}
      </Card>
    </div>
  );
}
