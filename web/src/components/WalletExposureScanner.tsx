"use client";

import { useState, type FormEvent } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowUpRight, LockKeyhole, ScanSearch, ShieldCheck } from "lucide-react";
import { FreshnessBadge } from "@/components/FreshnessBadge";
import { StatusBadge } from "@/components/StatusBadge";
import type { Freshness } from "@/lib/freshness";
import type { HealthStatus } from "@/lib/data";
import { formatCompactUsd, formatUsd } from "@/lib/format";

const publicExamples = [
  {
    name: "Kraken public custody reserve",
    address: "6LY1JzAFVZsP2a2xKrtU6znQMQ5h4i7tocWdgrkZzkzF",
  },
  {
    name: "Binance public custody reserve",
    address: "8DfHuYFv7VQ6wgcGtVDN2vtFn5ezF52hHNtPWYcqm8hU",
  },
] as const;

interface WalletHolding {
  symbol: string;
  name: string;
  mint_address: string | null;
  token_balance: number;
  mark_price_usd: number;
  mark_price_source: "dex_observation" | "reference_fallback";
  mark_price_note: string | null;
  value_usd: number;
  portfolio_share_pct: number | null;
  peg_health_score: number | null;
  status: HealthStatus;
  freshness: Freshness;
  snapshot_age_sec: number | null;
  loss_scenarios: Record<"-1%" | "-3%" | "-5%" | "-10%", number>;
}

interface WalletResponse {
  error?: string;
  attribution: string;
  privacy_note: string;
  holdings: WalletHolding[];
  summary: {
    total_stablecoin_exposure_usd: number;
    watch_warning_critical_exposure_usd: number;
    exposure_by_status_usd: Record<HealthStatus, number>;
    portfolio_loss_scenarios: Record<"-1%" | "-3%" | "-5%" | "-10%", number>;
    held_assets: number;
  };
}

const scenarios = [
  { key: "-1%" as const, label: "-1%", color: "var(--accent)" },
  { key: "-3%" as const, label: "-3%", color: "var(--watch)" },
  { key: "-5%" as const, label: "-5%", color: "var(--warning)" },
  { key: "-10%" as const, label: "-10%", color: "var(--critical)" },
];

function WalletLossTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: Array<{ payload: WalletHolding; dataKey: string; value: number }>;
}) {
  if (!active || !payload?.length) return null;
  const holding = payload[0].payload;
  return (
    <div className="chart-tooltip">
      <strong>{holding.symbol}</strong>
      {payload.map((item) => (
        <div className="chart-tooltip-line" key={item.dataKey}>
          <span>{item.dataKey.replace("loss_", "-")}%</span>
          <strong>{formatUsd(item.value)}</strong>
        </div>
      ))}
    </div>
  );
}

export function CollateralStressScanner() {
  const [address, setAddress] = useState("");
  const [result, setResult] = useState<WalletResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [scanning, setScanning] = useState(false);

  async function scanWallet(candidate: string) {
    setAddress(candidate);
    setResult(null);
    setError(null);
    setScanning(true);
    try {
      const response = await fetch("/api/collateral-stress", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ address: candidate.trim() }),
        cache: "no-store",
      });
      const payload = await response.json() as WalletResponse;
      if (!response.ok) {
        setError(payload.error ?? "The reserve stress scan could not be completed.");
        return;
      }
      setResult(payload);
    } catch {
      setError("The reserve scan could not reach the server. No address was saved.");
    } finally {
      setScanning(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void scanWallet(address);
  }

  const chartData = result?.holdings.map((holding) => ({
    ...holding,
    loss_1: holding.loss_scenarios["-1%"],
    loss_3: holding.loss_scenarios["-3%"],
    loss_5: holding.loss_scenarios["-5%"],
    loss_10: holding.loss_scenarios["-10%"],
  })) ?? [];

  return (
    <>
      <section className="panel wallet-scan-panel" aria-labelledby="wallet-input-heading">
        <div className="wallet-scan-heading">
          <div className="wallet-scan-icon"><LockKeyhole size={18} aria-hidden="true" /></div>
          <div>
            <h2 id="wallet-input-heading">Read-only reserve scan</h2>
            <p>Paste a protocol treasury, lending reserve, or collateral-vault address. No connection, signing, or address storage.</p>
          </div>
        </div>
        <form className="wallet-address-form" onSubmit={submit}>
          <label className="sr-only" htmlFor="wallet-address">Solana reserve or vault address</label>
          <input
            id="wallet-address"
            autoComplete="off"
            autoCapitalize="off"
            spellCheck={false}
            inputMode="text"
            placeholder="Paste a 32-byte Base58 reserve/vault address"
            value={address}
            onChange={(event) => setAddress(event.target.value)}
          />
          <button type="submit" disabled={scanning || !address.trim()}>
            <ScanSearch size={16} aria-hidden="true" />
            {scanning ? "Scanning…" : "Scan reserve"}
          </button>
        </form>
        <div className="wallet-examples">
          <span className="field-label">Public reserve/custody examples · balances can change</span>
          <div>
            {publicExamples.map((example) => (
              <button
                className="wallet-example-button"
                key={example.address}
                type="button"
                disabled={scanning}
                onClick={() => void scanWallet(example.address)}
              >
                {scanning ? "Loading…" : `Stress-test ${example.name}`}
              </button>
            ))}
          </div>
        </div>
        {error ? <p className="wallet-error" role="alert">{error}</p> : null}
        {scanning ? <p className="wallet-scan-status" role="status">Reading SPL Token and Token-2022 reserve holdings and latest market marks…</p> : null}
      </section>

      {result ? (
        <div className="wallet-results" aria-live="polite">
          <section className="wallet-kpi-grid" aria-label="Protocol reserve stress summary">
            <div className="kpi-panel">
              <span className="kpi-label">Tracked reserve value</span>
              <strong className="kpi-value tabular-nums">{formatUsd(result.summary.total_stablecoin_exposure_usd)}</strong>
              <span className="kpi-footnote">{result.summary.held_assets} tracked reserve asset{result.summary.held_assets === 1 ? "" : "s"} found</span>
            </div>
            <div className="kpi-panel">
              <span className="kpi-label">Watch / Warning / Critical Exposure</span>
              <strong className="kpi-value tabular-nums">{formatUsd(result.summary.watch_warning_critical_exposure_usd)}</strong>
              <span className="kpi-footnote">Unscored (Unknown) Exposure: {formatUsd(result.summary.exposure_by_status_usd.Unknown)}</span>
            </div>
            <div className="kpi-panel wallet-worst-case">
              <span className="kpi-label">Scenario loss · -10% depeg</span>
              <strong className="kpi-value tabular-nums">{formatUsd(result.summary.portfolio_loss_scenarios["-10%"])}</strong>
              <span className="kpi-footnote">Illustrative loss magnitude, not a forecast</span>
            </div>
          </section>

          {result.holdings.length === 0 ? (
            <section className="panel wallet-empty-state">
              <ShieldCheck size={21} aria-hidden="true" />
              <div>
                <h2>No tracked stablecoin reserve holdings found</h2>
                <p>This valid reserve address has no positive balance of the seven monitored mints across SPL Token or Token-2022.</p>
              </div>
            </section>
          ) : (
            <>
              <section className="section-block" aria-labelledby="wallet-holdings-heading">
                <div className="section-heading">
                  <div>
                    <h2 id="wallet-holdings-heading">Reserve holdings & depeg haircut scenarios</h2>
                    <p>Each loss is a positive magnitude under the stated price decline from the current mark.</p>
                  </div>
                  <span className="section-side-note">{result.holdings.length} assets held</span>
                </div>
                <div className="panel table-panel">
                  <div className="table-scroll">
                    <table className="data-table wallet-holdings-table">
                      <thead>
                        <tr>
                          <th scope="col">Reserve asset</th>
                          <th scope="col">Balance</th>
                          <th scope="col">Value</th>
                          <th scope="col">Portfolio</th>
                          <th scope="col">-1%</th>
                          <th scope="col">-3%</th>
                          <th scope="col">-5%</th>
                          <th scope="col">-10%</th>
                        </tr>
                      </thead>
                      <tbody>
                        {result.holdings.map((holding) => (
                          <tr key={holding.symbol}>
                            <th scope="row">
                              <span className="wallet-asset-name">{holding.symbol}</span>
                              <StatusBadge status={holding.status} />
                              {holding.peg_health_score === null
                                ? <small className="wallet-score">Score —</small>
                                : <small className="wallet-score">Score {holding.peg_health_score.toFixed(1)}</small>}
                              <FreshnessBadge
                                freshness={holding.freshness}
                                ageSeconds={holding.snapshot_age_sec}
                              />
                            </th>
                            <td className="tabular-nums">{holding.token_balance.toLocaleString("en-US", { maximumFractionDigits: 6 })}</td>
                            <td className="tabular-nums">
                              {formatUsd(holding.value_usd)}
                              {holding.mark_price_source === "reference_fallback"
                                ? <small className="wallet-fallback-note" title={holding.mark_price_note ?? undefined}>$1.00 reference fallback</small>
                                : null}
                            </td>
                            <td className="tabular-nums">{holding.portfolio_share_pct === null ? "—" : `${holding.portfolio_share_pct.toFixed(2)}%`}</td>
                            {scenarios.map(({ key }) => (
                              <td className="tabular-nums" key={key}>{formatUsd(holding.loss_scenarios[key])}</td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                      <tfoot>
                        <tr>
                          <th scope="row">Portfolio total</th>
                          <td>—</td>
                          <td className="tabular-nums">{formatUsd(result.summary.total_stablecoin_exposure_usd)}</td>
                          <td className="tabular-nums">100.00%</td>
                          {scenarios.map(({ key }) => (
                            <td className="tabular-nums" key={key}>{formatUsd(result.summary.portfolio_loss_scenarios[key])}</td>
                          ))}
                        </tr>
                      </tfoot>
                    </table>
                  </div>
                  <p className="wallet-method-note">A clearly marked $1.00 reference is used only when no usable recent DEX price exists. It is not presented as a live market quote.</p>
                </div>
              </section>

              <section className="panel chart-panel wallet-loss-chart" aria-labelledby="wallet-chart-heading">
                <div className="panel-heading">
                  <div>
                    <h2 id="wallet-chart-heading">Bad-debt sensitivity by reserve asset</h2>
                    <p>Grouped scenario loss magnitudes · USD</p>
                  </div>
                </div>
                <div className="chart-wrap wallet-chart-wrap">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chartData} layout="vertical" margin={{ top: 8, right: 24, bottom: 4, left: 8 }}>
                      <CartesianGrid stroke="var(--line-subtle)" strokeDasharray="3 5" horizontal={false} />
                      <XAxis type="number" tickFormatter={(value: number) => formatCompactUsd(value)} />
                      <YAxis type="category" dataKey="symbol" width={55} />
                      <Tooltip content={<WalletLossTooltip />} />
                      {scenarios.map(({ key, label, color }) => (
                        <Bar
                          dataKey={`loss_${key.slice(1, -1)}`}
                          name={label}
                          fill={color}
                          key={key}
                          radius={[0, 3, 3, 0]}
                        />
                      ))}
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <div className="chart-legend">
                  {scenarios.map(({ key, label, color }) => (
                    <span key={key}><i style={{ backgroundColor: color }} />{label} depeg</span>
                  ))}
                </div>
              </section>
            </>
          )}

          <p className="wallet-privacy-note"><LockKeyhole size={14} aria-hidden="true" /> {result.privacy_note}</p>
          <p className="attribution-line">{result.attribution} <span>·</span> Reserve balances are read-only observations from Helius Solana RPC.</p>
        </div>
      ) : null}

      <div className="wallet-example-sources">
        {publicExamples.map((example) => (
          <a
            href={`https://solscan.io/account/${encodeURIComponent(example.address)}`}
            target="_blank"
            rel="noreferrer"
            key={example.address}
          >
            View {example.name} on Solscan <ArrowUpRight size={12} aria-hidden="true" />
          </a>
        ))}
      </div>
    </>
  );
}
