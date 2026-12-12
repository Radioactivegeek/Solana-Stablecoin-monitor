"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatPercent } from "@/lib/format";

export interface SlippagePoint {
  label: string;
  slippage_pct: number | null;
}

function SlippageTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: Array<{ value: number | null }>;
  label?: string;
}) {
  if (!active || !payload?.length) return null;
  const value = payload[0]?.value ?? null;
  return (
    <div className="chart-tooltip">
      <p>{label} exit</p>
      <div className="chart-tooltip-line">
        <span>Estimated slippage</span>
        <strong>{formatPercent(value, 2)}</strong>
      </div>
    </div>
  );
}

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
      <section className="panel chart-panel" aria-labelledby="slippage-curve-heading">
        <div className="panel-heading">
          <div>
            <h2 id="slippage-curve-heading">Exit Slippage Curve</h2>
            <p>Constant-product estimate by institutional exit size</p>
          </div>
        </div>
        {values.length === 0 ? (
          <div className="chart-empty">Exit slippage is unavailable for this snapshot.</div>
        ) : (
          <div className="chart-wrap asset-bar-chart">
            <ResponsiveContainer width="100%" height={220}>
              <BarChart data={slippage} margin={{ top: 12, right: 12, bottom: 4, left: 0 }}>
                <CartesianGrid stroke="var(--border)" strokeDasharray="3 5" vertical={false} />
                <XAxis dataKey="label" />
                <YAxis
                  width={64}
                  tickFormatter={(value: number) => `${value.toFixed(value < 1 ? 2 : 1)}%`}
                />
                <Tooltip content={<SlippageTooltip />} />
                {showBonusLine ? (
                  <ReferenceLine
                    y={2}
                    stroke="var(--highlight)"
                    strokeDasharray="4 4"
                    label={{ value: "2% liquidation bonus", fill: "var(--highlight)", fontSize: 10, position: "insideTopRight" }}
                  />
                ) : null}
                <Bar dataKey="slippage_pct" fill="var(--accent)" radius={[4, 4, 0, 0]} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </section>

      <section className="panel flow-composition-panel" aria-labelledby="order-flow-heading">
        <div className="panel-heading">
          <div>
            <h2 id="order-flow-heading">Order Flow &amp; Holder Mix</h2>
            <p>5m buy/sell pressure and top-10 concentration</p>
          </div>
        </div>

        <div className="flow-block">
          <div className="flow-row-label">
            <span>5m Buy vs Sell</span>
            <strong className="tabular-nums">
              {buyShare === null || sellShare === null
                ? "No trades"
                : `${buyShare.toFixed(1)}% buy / ${sellShare.toFixed(1)}% sell`}
            </strong>
          </div>
          <div className="flow-split-bar" aria-hidden="true">
            <span
              className="flow-buy"
              style={{ width: `${buyShare ?? 0}%` }}
            />
            <span
              className="flow-sell"
              style={{ width: `${sellShare ?? 0}%` }}
            />
          </div>
        </div>

        <div className="flow-block">
          <div className="flow-row-label">
            <span>Non-Exchange vs Exchange</span>
            <strong className="tabular-nums">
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
      </section>
    </div>
  );
}
