"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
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
import { formatPercent } from "@/lib/format";

export interface SlippagePoint {
  label: string;
  slippage_pct: number | null;
}

const slippageConfig: ChartConfig = {
  slippage_pct: {
    label: "Estimated slippage",
    color: "#2E5CB8",
  },
};

export function AssetVisuals({
  slippage,
  sellPressureRatio,
  nonExchangeTop10Pct,
  exchangeSharePct,
}: {
  slippage: SlippagePoint[];
  sellPressureRatio: number | null;
  nonExchangeTop10Pct: number | null;
  exchangeSharePct: number | null;
}) {
  const values = slippage
    .map((point) => point.slippage_pct)
    .filter((value): value is number => value !== null && Number.isFinite(value));
  const maxValue = values.length ? Math.max(...values) : 0;
  const showBonusLine = maxValue >= 2.0;
  const sellShare = sellPressureRatio === null ? null : sellPressureRatio * 100;
  const buyShare = sellShare === null ? null : 100 - sellShare;
  const nonExchange = nonExchangeTop10Pct ?? null;
  const exchange = exchangeSharePct ?? null;
  const holderTotal =
    nonExchange !== null || exchange !== null
      ? Math.max((nonExchange ?? 0) + (exchange ?? 0), 1)
      : 1;

  return (
    <div className="asset-visual-grid">
      <Card className="p-4 sm:p-5 gap-3 min-w-0" aria-labelledby="slippage-curve-heading">
        <div className="panel-heading">
          <div>
            <h2 id="slippage-curve-heading">Exit Slippage Curve</h2>
            <p>Constant-product estimate by institutional exit size</p>
          </div>
        </div>
        {values.length === 0 ? (
          <div className="chart-empty">Exit slippage is unavailable for this snapshot.</div>
        ) : (
          <ChartContainer config={slippageConfig} height={220}>
            <BarChart data={slippage} margin={{ top: 12, right: 12, bottom: 4, left: 0 }}>
              <CartesianGrid stroke="#1E2433" strokeDasharray="3 5" vertical={false} />
              <XAxis dataKey="label" />
              <YAxis
                width={64}
                tickFormatter={(value: number) => `${value.toFixed(value < 1 ? 2 : 1)}%`}
              />
              <ChartTooltip
                content={
                  <ChartTooltipContent
                    labelFormatter={(label) => `${label ?? ""} exit`}
                    valueFormatter={(value) =>
                      typeof value === "number" ? formatPercent(value, 2) : "—"
                    }
                  />
                }
              />
              {showBonusLine ? (
                <ReferenceLine
                  y={2}
                  stroke="#F3A257"
                  strokeDasharray="4 4"
                  label={{
                    value: "2% liquidation bonus",
                    fill: "#F3A257",
                    fontSize: 10,
                    position: "insideTopRight",
                  }}
                />
              ) : null}
              <Bar
                dataKey="slippage_pct"
                name="Estimated slippage"
                fill="#2E5CB8"
                radius={[4, 4, 0, 0]}
                isAnimationActive={false}
              />
            </BarChart>
          </ChartContainer>
        )}
      </Card>

      <Card className="flow-composition-panel" aria-labelledby="order-flow-heading">
        <div className="panel-heading">
          <div>
            <h2 id="order-flow-heading">Order Flow &amp; Holder Mix</h2>
            <p>5m buy/sell pressure and top-10 concentration</p>
          </div>
        </div>

        <div className="flow-block">
          <div className="flow-row-label">
            <span>5m Buy vs Sell</span>
            <strong className="font-mono tabular-nums">
              {buyShare === null || sellShare === null
                ? "No trades"
                : `${buyShare.toFixed(1)}% buy / ${sellShare.toFixed(1)}% sell`}
            </strong>
          </div>
          <div className="flow-split-bar" aria-hidden="true">
            <span className="flow-buy" style={{ width: `${buyShare ?? 0}%` }} />
            <span className="flow-sell" style={{ width: `${sellShare ?? 0}%` }} />
          </div>
        </div>

        <div className="flow-block">
          <div className="flow-row-label">
            <span>Non-Exchange vs Exchange</span>
            <strong className="font-mono tabular-nums">
              {nonExchange === null && exchange === null
                ? "Unavailable"
                : `${formatPercent(nonExchange, 2)} / ${formatPercent(exchange, 2)}`}
            </strong>
          </div>
          <div className="flow-split-bar" aria-hidden="true">
            <span
              className="flow-wallet"
              style={{ width: `${((nonExchange ?? 0) / holderTotal) * 100}%` }}
            />
            <span
              className="flow-exchange"
              style={{ width: `${((exchange ?? 0) / holderTotal) * 100}%` }}
            />
          </div>
          <div className="flow-split-labels">
            <span>Non-exchange top-10</span>
            <span>Exchange / protocol</span>
          </div>
          <p className="flow-note">Non-exchange top-10 share vs exchange/protocol top-20 share.</p>
        </div>
      </Card>
    </div>
  );
}
