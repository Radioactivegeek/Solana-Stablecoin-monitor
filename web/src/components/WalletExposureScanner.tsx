"use client";

import { useState, type FormEvent } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { LockKeyhole, ScanSearch, ShieldCheck } from "lucide-react";
import { StatusBadge } from "@/components/StatusBadge";
import type { HealthStatus } from "@/lib/data";
import { formatCompactUsd, formatUsd } from "@/lib/format";

const publicExamples = [
  {
    name: "Kraken Custody Reserve",
    address: "FWznbcNXWQuHTawe9RxvQ2LdCENssh12dsznf4RiouN5",
  },
  {
    name: "Binance Custody Reserve",
    address: "8DfHuYFv7VQ6wgcGtVDN2vtFn5ezF52hHNtPWYcqm8hU",
  },
  {
    name: "Circle USDC Treasury",
    address: "7VHUFJHWu2CuExkJcJrzhQPJ2oygupTWkL2A2For4BmE",
  },
] as const;

const compositionColors = [
  "var(--accent)",
  "var(--highlight)",
  "var(--positive)",
  "var(--negative)",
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
  loss_scenarios: Record<"-1%" | "-3%" | "-5%" | "-10%", number>;
}

interface WalletResponse {
  error?: string;
  attribution: string;
  privacy_note: string;
  holdings: WalletHolding[];
  account_profile?: AccountProfile;
  top_holders?: TopHolders;
  summary: {
    total_stablecoin_exposure_usd: number;
    watch_warning_critical_exposure_usd: number;
    exposure_by_status_usd: Record<HealthStatus, number>;
    portfolio_loss_scenarios: Record<"-1%" | "-3%" | "-5%" | "-10%", number>;
    held_assets: number;
  };
}

interface AccountProfile {
  address: string;
  label: string | null;
  account_type: "owner_wallet" | "token_account";
  parent_owner: string | null;
  sol_balance: number | null;
  solscan_url: string;
}

interface TopHolder {
  rank: number;
  address_short: string;
  label: string | null;
  share_pct: number | null;
  is_exchange: boolean;
}

interface TopHolders {
  symbol: string;
  holders: TopHolder[];
}

const scenarios = [
  { key: "-1%" as const, label: "-1%", color: "var(--accent)" },
  { key: "-3%" as const, label: "-3%", color: "var(--highlight)" },
  { key: "-5%" as const, label: "-5%", color: "var(--warning)" },
  { key: "-10%" as const, label: "-10%", color: "var(--negative)" },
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

function CompositionTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: Array<{ payload: { symbol: string; value_usd: number; share_pct: number | null } }>;
}) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  return (
    <div className="chart-tooltip">
      <strong>{row.symbol}</strong>
      <div className="chart-tooltip-line">
        <span>Value</span>
        <strong>{formatUsd(row.value_usd)}</strong>
      </div>
      <div className="chart-tooltip-line">
        <span>Allocation</span>
        <strong>{row.share_pct === null ? "—" : `${row.share_pct.toFixed(1)}%`}</strong>
      </div>
    </div>
  );
}

function HolderTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: Array<{ payload: TopHolder }>;
}) {
  if (!active || !payload?.length) return null;
  const holder = payload[0].payload;
  return (
    <div className="chart-tooltip">
      <strong>
        #{holder.rank} {holder.address_short}
      </strong>
      {holder.label ? <p>{holder.label}</p> : null}
      <div className="chart-tooltip-line">
        <span>Supply share</span>
        <strong>{holder.share_pct === null ? "—" : `${holder.share_pct.toFixed(2)}%`}</strong>
      </div>
      <div className="chart-tooltip-line">
        <span>Class</span>
        <strong>{holder.is_exchange ? "Exchange / protocol" : "Non-exchange"}</strong>
      </div>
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
      const payload = (await response.json()) as WalletResponse;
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

  const chartData =
    result?.holdings.map((holding) => ({
      ...holding,
      loss_1: holding.loss_scenarios["-1%"],
      loss_3: holding.loss_scenarios["-3%"],
      loss_5: holding.loss_scenarios["-5%"],
      loss_10: holding.loss_scenarios["-10%"],
    })) ?? [];

  const profile = result?.account_profile ?? null;
  const compositionData =
    result?.holdings.map((holding) => ({
      symbol: holding.symbol,
      value_usd: holding.value_usd,
      share_pct: holding.portfolio_share_pct,
    })) ?? [];
  const holderRows = result?.top_holders?.holders ?? [];
  const holderChartHeight = Math.max(190, holderRows.length * 26 + 40);
  const solBalanceText =
    profile?.sol_balance === null || profile?.sol_balance === undefined
      ? "Unknown"
      : `${profile.sol_balance.toLocaleString("en-US", { maximumFractionDigits: 4 })} SOL`;

  return (
    <>
      <section className="panel wallet-scan-panel" aria-labelledby="wallet-input-heading">
        <div className="wallet-scan-heading">
          <div className="wallet-scan-icon">
            <LockKeyhole size={18} aria-hidden="true" />
          </div>
          <div>
            <h2 id="wallet-input-heading">Read-only reserve scan</h2>
            <p>No wallet connection, signing, or address storage.</p>
          </div>
        </div>

        <form className="wallet-address-form" onSubmit={submit}>
          <label className="sr-only" htmlFor="wallet-address">
            Solana reserve or vault address
          </label>
          <input
            id="wallet-address"
            autoComplete="off"
            autoCapitalize="off"
            spellCheck={false}
            inputMode="text"
            placeholder="Paste a 32-byte Base58 reserve or vault address"
            value={address}
            onChange={(event) => setAddress(event.target.value)}
          />
          <button type="submit" disabled={scanning || !address.trim()}>
            <ScanSearch size={16} aria-hidden="true" />
            {scanning ? "Scanning…" : "Scan reserve"}
          </button>
        </form>

        <div className="wallet-preset-row">
          <span className="field-label">Presets:</span>
          {publicExamples.map((example) => (
            <button
              className="wallet-preset-pill"
              key={example.address}
              type="button"
              disabled={scanning}
              onClick={() => void scanWallet(example.address)}
            >
              {example.name}
            </button>
          ))}
        </div>

        {error ? (
          <p className="wallet-error" role="alert">
            {error}
          </p>
        ) : null}
        {scanning ? (
          <p className="wallet-scan-status" role="status">
            Reading SPL Token &amp; Token-2022 balances…
          </p>
        ) : null}
      </section>

      {result ? (
        <div className="wallet-results" aria-live="polite">
          {profile ? (
            <section className="panel account-profile-card" aria-labelledby="account-profile-heading">
              <div className="account-profile-main">
                <div>
                  <p className="account-profile-kicker">Scanned account</p>
                  <h2 id="account-profile-heading">{profile.label ?? "Unlabeled Solana Wallet"}</h2>
                  <div className="account-profile-meta">
                    <span
                      className={`account-type-badge ${
                        profile.account_type === "token_account"
                          ? "badge-token-account"
                          : "badge-owner-wallet"
                      }`}
                    >
                      {profile.account_type === "token_account" ? "Single Token Account" : "Owner Wallet"}
                    </span>
                    <span className="account-profile-address">{profile.address}</span>
                  </div>
                  {profile.parent_owner ? (
                    <p className="account-profile-parent">
                      Owner:{" "}
                      <a
                        href={`https://solscan.io/account/${profile.parent_owner}`}
                        target="_blank"
                        rel="noreferrer noopener"
                      >
                        {profile.parent_owner}
                      </a>
                    </p>
                  ) : null}
                </div>
                <div className="account-profile-stats">
                  <span className="kpi-label">SOL Balance</span>
                  <strong className="tabular-nums">{solBalanceText}</strong>
                  <a
                    className="solscan-link"
                    href={profile.solscan_url}
                    target="_blank"
                    rel="noreferrer noopener"
                  >
                    View on Solscan ↗
                  </a>
                </div>
              </div>
            </section>
          ) : null}

          <section className="wallet-kpi-grid" aria-label="Protocol reserve stress summary">
            <div className="kpi-panel">
              <span className="kpi-label">Total Tracked Reserves</span>
              <strong className="kpi-value tabular-nums">
                {formatUsd(result.summary.total_stablecoin_exposure_usd)}
              </strong>
              <span className="kpi-footnote">
                {result.summary.held_assets} tracked asset{result.summary.held_assets === 1 ? "" : "s"}
              </span>
            </div>
            <div className="kpi-panel">
              <span className="kpi-label">Watch / Warning / Critical Exposure</span>
              <strong className="kpi-value tabular-nums">
                {formatUsd(result.summary.watch_warning_critical_exposure_usd)}
              </strong>
              <span className="kpi-footnote">
                Unscored (Unknown) Exposure: {formatUsd(result.summary.exposure_by_status_usd.Unknown)}
              </span>
            </div>
            <div className="kpi-panel wallet-worst-case">
              <span className="kpi-label">Worst-Case -10% Haircut</span>
              <strong className="kpi-value tabular-nums">
                {formatUsd(result.summary.portfolio_loss_scenarios["-10%"])}
              </strong>
            </div>
          </section>

          <section
            className="collateral-charts-grid"
            style={holderRows.length === 0 ? { gridTemplateColumns: "minmax(0, 1fr)" } : undefined}
            aria-label="Reserve composition and holder concentration"
          >
            <div className="panel chart-panel collateral-chart-panel" aria-labelledby="reserve-composition-heading">
              <div className="panel-heading">
                <div>
                  <h2 id="reserve-composition-heading">Reserve Composition</h2>
                  <p>USD value and % allocation per held stablecoin</p>
                </div>
              </div>
              {compositionData.length === 0 ? (
                <div className="chart-empty">No tracked stablecoin holdings to chart.</div>
              ) : (
                <div className="collateral-chart-wrap">
                  <ResponsiveContainer
                    width="100%"
                    height={Math.max(180, compositionData.length * 34 + 40)}
                  >
                    <BarChart
                      data={compositionData}
                      layout="vertical"
                      margin={{ top: 4, right: 22, bottom: 4, left: 4 }}
                      barCategoryGap={12}
                    >
                      <CartesianGrid stroke="var(--border)" strokeDasharray="3 5" horizontal={false} />
                      <XAxis type="number" tickFormatter={(value: number) => formatCompactUsd(value)} />
                      <YAxis type="category" dataKey="symbol" width={56} />
                      <Tooltip content={<CompositionTooltip />} />
                      <Bar dataKey="value_usd" radius={[0, 4, 4, 0]} isAnimationActive={false}>
                        {compositionData.map((row, index) => (
                          <Cell
                            key={row.symbol}
                            fill={compositionColors[index % compositionColors.length]}
                          />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
              <div className="chart-legend">
                <span>
                  <i style={{ backgroundColor: "var(--accent)" }} />
                  Tracked reserve value (USD)
                </span>
              </div>
            </div>

            {holderRows.length > 0 ? (
              <div className="panel chart-panel collateral-chart-panel" aria-labelledby="top-holders-heading">
                <div className="panel-heading">
                  <div>
                    <h2 id="top-holders-heading">
                      Top-10 Holders · {result.top_holders?.symbol ?? "USDC"}
                    </h2>
                    <p>Share of supply held by the largest Solana accounts</p>
                  </div>
                </div>
                <div className="collateral-chart-wrap">
                  <ResponsiveContainer width="100%" height={holderChartHeight}>
                    <BarChart
                      data={holderRows}
                      layout="vertical"
                      margin={{ top: 4, right: 26, bottom: 4, left: 4 }}
                      barCategoryGap={8}
                    >
                      <CartesianGrid stroke="var(--border)" strokeDasharray="3 5" horizontal={false} />
                      <XAxis type="number" tickFormatter={(value: number) => `${value.toFixed(1)}%`} />
                      <YAxis type="category" dataKey="address_short" width={98} />
                      <Tooltip content={<HolderTooltip />} />
                      <Bar dataKey="share_pct" radius={[0, 4, 4, 0]} isAnimationActive={false}>
                        {holderRows.map((holder) => (
                          <Cell
                            key={holder.rank}
                            fill={holder.is_exchange ? "var(--highlight)" : "var(--accent)"}
                          />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <div className="chart-legend">
                  <span>
                    <i style={{ backgroundColor: "var(--highlight)" }} />
                    Exchange / protocol vault
                  </span>
                  <span>
                    <i style={{ backgroundColor: "var(--accent)" }} />
                    Non-exchange wallet
                  </span>
                </div>
              </div>
            ) : null}
          </section>

          {result.holdings.length === 0 ? (
            <section className="panel wallet-empty-state">
              <ShieldCheck size={21} aria-hidden="true" />
              <div>
                <h2>No tracked stablecoin reserve holdings found</h2>
                <p>This valid address holds none of the seven monitored stablecoin mints.</p>
              </div>
            </section>
          ) : (
            <>
              <section className="panel chart-panel wallet-loss-chart" aria-labelledby="wallet-chart-heading">
                <div className="panel-heading">
                  <div>
                    <h2 id="wallet-chart-heading">Depeg Haircut Sensitivity</h2>
                    <p>Scenario loss magnitudes across -1%, -3%, -5%, and -10% haircuts (USD)</p>
                  </div>
                </div>
                <div className="chart-wrap wallet-chart-wrap">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chartData} layout="vertical" margin={{ top: 8, right: 24, bottom: 4, left: 8 }}>
                      <CartesianGrid stroke="var(--border)" strokeDasharray="3 5" horizontal={false} />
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
                    <span key={key}>
                      <i style={{ backgroundColor: color }} />
                      {label} depeg
                    </span>
                  ))}
                </div>
              </section>

              <section className="section-block" aria-labelledby="wallet-holdings-heading">
                <div className="section-heading">
                  <div>
                    <h2 id="wallet-holdings-heading">Reserve Holdings</h2>
                  </div>
                  <span className="section-side-note">{result.holdings.length} held</span>
                </div>
                <div className="panel table-panel">
                  <div className="table-scroll">
                    <table className="data-table wallet-holdings-compact">
                      <thead>
                        <tr>
                          <th scope="col">Asset</th>
                          <th scope="col">Status</th>
                          <th scope="col">Balance</th>
                          <th scope="col">Value</th>
                          <th scope="col">Share</th>
                          <th scope="col">-1%</th>
                          <th scope="col">-3%</th>
                          <th scope="col">-5%</th>
                          <th scope="col">-10%</th>
                        </tr>
                      </thead>
                      <tbody>
                        {result.holdings.map((holding) => (
                          <tr key={holding.symbol}>
                            <th scope="row">{holding.symbol}</th>
                            <td>
                              <StatusBadge status={holding.status} />
                            </td>
                            <td className="tabular-nums">
                              {holding.token_balance.toLocaleString("en-US", { maximumFractionDigits: 2 })}
                            </td>
                            <td className="tabular-nums">{formatUsd(holding.value_usd)}</td>
                            <td className="tabular-nums">
                              {holding.portfolio_share_pct === null ? "—" : `${holding.portfolio_share_pct.toFixed(1)}%`}
                            </td>
                            {scenarios.map(({ key }) => (
                              <td className="tabular-nums" key={key}>
                                {formatUsd(holding.loss_scenarios[key])}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                      <tfoot>
                        <tr>
                          <th scope="row">Total</th>
                          <td>—</td>
                          <td>—</td>
                          <td className="tabular-nums">{formatUsd(result.summary.total_stablecoin_exposure_usd)}</td>
                          <td className="tabular-nums">100.0%</td>
                          {scenarios.map(({ key }) => (
                            <td className="tabular-nums" key={key}>
                              {formatUsd(result.summary.portfolio_loss_scenarios[key])}
                            </td>
                          ))}
                        </tr>
                      </tfoot>
                    </table>
                  </div>
                </div>
              </section>
            </>
          )}
        </div>
      ) : null}
    </>
  );
}
