"use client";

import { useState, type FormEvent } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  XAxis,
  YAxis,
} from "recharts";
import { LockKeyhole, ScanSearch, ShieldCheck } from "lucide-react";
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
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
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
  "#2E5CB8",
  "#F3A257",
  "#34D399",
  "#F87171",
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
  { key: "-1%" as const, label: "-1%", color: "#2E5CB8" },
  { key: "-3%" as const, label: "-3%", color: "#F3A257" },
  { key: "-5%" as const, label: "-5%", color: "#BB7125" },
  { key: "-10%" as const, label: "-10%", color: "#F87171" },
];

const compositionChartConfig: ChartConfig = {
  value_usd: { label: "Reserve USD", color: "#2E5CB8" },
};

const holderChartConfig: ChartConfig = {
  share_pct: { label: "Supply share", color: "#2E5CB8" },
};

const lossChartConfig: ChartConfig = {
  loss_1: { label: "-1%", color: "#2E5CB8" },
  loss_3: { label: "-3%", color: "#F3A257" },
  loss_5: { label: "-5%", color: "#BB7125" },
  loss_10: { label: "-10%", color: "#F87171" },
};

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
      <Card className="p-5" aria-labelledby="wallet-input-heading">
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
          <Button type="submit" size="lg" disabled={scanning || !address.trim()} className="h-[44px]">
            <ScanSearch size={16} aria-hidden="true" />
            {scanning ? "Scanning…" : "Scan reserve"}
          </Button>
        </form>

        <div className="wallet-preset-row">
          <span className="field-label">Presets:</span>
          {publicExamples.map((example) => (
            <Button
              key={example.address}
              variant="secondary"
              size="pill"
              type="button"
              disabled={scanning}
              onClick={() => void scanWallet(example.address)}
            >
              {example.name}
            </Button>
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
      </Card>

      {result ? (
        <div className="wallet-results" aria-live="polite">
          {profile ? (
            <Card className="account-profile-card" aria-labelledby="account-profile-heading">
              <div className="account-profile-main">
                <div>
                  <p className="account-profile-kicker">Scanned account</p>
                  <h2 id="account-profile-heading">{profile.label ?? "Unlabeled Solana Wallet"}</h2>
                  <div className="account-profile-meta">
                    <Badge variant={profile.account_type === "token_account" ? "watch" : "default"}>
                      {profile.account_type === "token_account" ? "Single Token Account" : "Owner Wallet"}
                    </Badge>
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
                  <strong className="font-mono tabular-nums">{solBalanceText}</strong>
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
            </Card>
          ) : null}

          <section className="wallet-kpi-grid" aria-label="Protocol reserve stress summary">
            <Card className="p-4 gap-1.5">
              <span className="kpi-label">Total Tracked Reserves</span>
              <strong className="kpi-value font-mono tabular-nums">
                {formatUsd(result.summary.total_stablecoin_exposure_usd)}
              </strong>
              <span className="kpi-footnote">
                {result.summary.held_assets} tracked asset{result.summary.held_assets === 1 ? "" : "s"}
              </span>
            </Card>
            <Card className="p-4 gap-1.5">
              <span className="kpi-label">Watch / Warning / Critical Exposure</span>
              <strong className="kpi-value font-mono tabular-nums">
                {formatUsd(result.summary.watch_warning_critical_exposure_usd)}
              </strong>
              <span className="kpi-footnote">
                Unscored (Unknown) Exposure: {formatUsd(result.summary.exposure_by_status_usd.Unknown)}
              </span>
            </Card>
            <Card className="p-4 gap-1.5 wallet-worst-case">
              <span className="kpi-label">Worst-Case -10% Haircut</span>
              <strong className="kpi-value font-mono tabular-nums">
                {formatUsd(result.summary.portfolio_loss_scenarios["-10%"])}
              </strong>
              <span className="kpi-footnote">Illustrative stress magnitude</span>
            </Card>
          </section>

          <section
            className="collateral-charts-grid"
            style={holderRows.length === 0 ? { gridTemplateColumns: "minmax(0, 1fr)" } : undefined}
            aria-label="Reserve composition and holder concentration"
          >
            <Card className="collateral-chart-panel" aria-labelledby="reserve-composition-heading">
              <div className="panel-heading">
                <div>
                  <h2 id="reserve-composition-heading">Reserve Composition</h2>
                  <p>USD value and % allocation per held stablecoin</p>
                </div>
              </div>
              {compositionData.length === 0 ? (
                <div className="chart-empty">No tracked stablecoin holdings to chart.</div>
              ) : (
                <ChartContainer
                  config={compositionChartConfig}
                  height={Math.max(180, compositionData.length * 34 + 40)}
                >
                  <BarChart
                    data={compositionData}
                    layout="vertical"
                    margin={{ top: 4, right: 22, bottom: 4, left: 4 }}
                    barCategoryGap={12}
                  >
                    <CartesianGrid stroke="#1E2433" strokeDasharray="3 5" horizontal={false} />
                    <XAxis type="number" tickFormatter={(value: number) => formatCompactUsd(value)} />
                    <YAxis type="category" dataKey="symbol" width={56} />
                    <ChartTooltip
                      cursor={{ fill: "rgba(46, 92, 184, 0.08)" }}
                      content={
                        <ChartTooltipContent
                          valueFormatter={(value) =>
                            typeof value === "number" ? formatUsd(value) : "—"
                          }
                        />
                      }
                    />
                    <Bar dataKey="value_usd" name="Value" radius={[0, 4, 4, 0]} isAnimationActive={false}>
                      {compositionData.map((row, index) => (
                        <Cell
                          key={row.symbol}
                          fill={compositionColors[index % compositionColors.length]}
                        />
                      ))}
                    </Bar>
                  </BarChart>
                </ChartContainer>
              )}
              <div className="chart-legend">
                <span>
                  <i style={{ backgroundColor: "#2E5CB8" }} />
                  Tracked reserve value (USD)
                </span>
              </div>
            </Card>

            {holderRows.length > 0 ? (
              <Card className="collateral-chart-panel" aria-labelledby="top-holders-heading">
                <div className="panel-heading">
                  <div>
                    <h2 id="top-holders-heading">
                      Top-10 Holders · {result.top_holders?.symbol ?? "USDC"}
                    </h2>
                    <p>Share of supply held by the largest Solana accounts</p>
                  </div>
                </div>
                <ChartContainer config={holderChartConfig} height={holderChartHeight}>
                  <BarChart
                    data={holderRows}
                    layout="vertical"
                    margin={{ top: 4, right: 26, bottom: 4, left: 4 }}
                    barCategoryGap={8}
                  >
                    <CartesianGrid stroke="#1E2433" strokeDasharray="3 5" horizontal={false} />
                    <XAxis type="number" tickFormatter={(value: number) => `${value.toFixed(1)}%`} />
                    <YAxis type="category" dataKey="address_short" width={98} />
                    <ChartTooltip
                      cursor={{ fill: "rgba(46, 92, 184, 0.08)" }}
                      content={
                        <ChartTooltipContent
                          valueFormatter={(value) =>
                            typeof value === "number" ? `${value.toFixed(2)}%` : "—"
                          }
                        />
                      }
                    />
                    <Bar dataKey="share_pct" name="Supply share" radius={[0, 4, 4, 0]} isAnimationActive={false}>
                      {holderRows.map((holder) => (
                        <Cell
                          key={holder.rank}
                          fill={holder.is_exchange ? "#F3A257" : "#2E5CB8"}
                        />
                      ))}
                    </Bar>
                  </BarChart>
                </ChartContainer>
                <div className="chart-legend">
                  <span>
                    <i style={{ backgroundColor: "#F3A257" }} />
                    Exchange / protocol vault
                  </span>
                  <span>
                    <i style={{ backgroundColor: "#2E5CB8" }} />
                    Non-exchange wallet
                  </span>
                </div>
              </Card>
            ) : null}
          </section>

          {result.holdings.length === 0 ? (
            <Card className="wallet-empty-state">
              <ShieldCheck size={21} aria-hidden="true" />
              <div>
                <h2>No tracked stablecoin reserve holdings found</h2>
                <p>This valid address holds none of the seven monitored stablecoin mints.</p>
              </div>
            </Card>
          ) : (
            <>
              <Card className="p-4 sm:p-5 gap-3 mt-4" aria-labelledby="wallet-chart-heading">
                <div className="panel-heading">
                  <div>
                    <h2 id="wallet-chart-heading">Depeg Haircut Sensitivity</h2>
                    <p>Scenario loss magnitudes across -1%, -3%, -5%, and -10% haircuts (USD)</p>
                  </div>
                </div>
                <ChartContainer config={lossChartConfig} height={300}>
                  <BarChart data={chartData} layout="vertical" margin={{ top: 8, right: 24, bottom: 4, left: 8 }}>
                    <CartesianGrid stroke="#1E2433" strokeDasharray="3 5" horizontal={false} />
                    <XAxis type="number" tickFormatter={(value: number) => formatCompactUsd(value)} />
                    <YAxis type="category" dataKey="symbol" width={55} />
                    <ChartTooltip
                      cursor={{ fill: "rgba(46, 92, 184, 0.08)" }}
                      content={
                        <ChartTooltipContent
                          valueFormatter={(value) =>
                            typeof value === "number" ? formatUsd(value) : "—"
                          }
                        />
                      }
                    />
                    {scenarios.map(({ key, label, color }) => (
                      <Bar
                        dataKey={`loss_${key.slice(1, -1)}`}
                        name={label}
                        fill={color}
                        key={key}
                        radius={[0, 3, 3, 0]}
                        isAnimationActive={false}
                      />
                    ))}
                  </BarChart>
                </ChartContainer>
                <div className="chart-legend">
                  {scenarios.map(({ key, label, color }) => (
                    <span key={key}>
                      <i style={{ backgroundColor: color }} />
                      {label} depeg
                    </span>
                  ))}
                </div>
              </Card>

              <section className="section-block" aria-labelledby="wallet-holdings-heading">
                <div className="section-heading">
                  <div>
                    <h2 id="wallet-holdings-heading">Reserve Holdings</h2>
                  </div>
                  <span className="section-side-note font-mono">{result.holdings.length} held</span>
                </div>
                <Card className="overflow-hidden">
                  <CardContent className="p-0">
                    <Table className="wallet-holdings-compact">
                      <TableHeader>
                        <TableRow className="hover:bg-transparent">
                          <TableHead>Asset</TableHead>
                          <TableHead>Status</TableHead>
                          <TableHead>Balance</TableHead>
                          <TableHead>Value</TableHead>
                          <TableHead>Share</TableHead>
                          <TableHead>-1%</TableHead>
                          <TableHead>-3%</TableHead>
                          <TableHead>-5%</TableHead>
                          <TableHead>-10%</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {result.holdings.map((holding) => (
                          <TableRow key={holding.symbol}>
                            <TableCell className="font-semibold text-foreground">{holding.symbol}</TableCell>
                            <TableCell>
                              <StatusBadge status={holding.status} />
                            </TableCell>
                            <TableCell className="font-mono tabular-nums">
                              {holding.token_balance.toLocaleString("en-US", { maximumFractionDigits: 2 })}
                            </TableCell>
                            <TableCell className="font-mono tabular-nums">{formatUsd(holding.value_usd)}</TableCell>
                            <TableCell className="font-mono tabular-nums">
                              {holding.portfolio_share_pct === null ? "—" : `${holding.portfolio_share_pct.toFixed(1)}%`}
                            </TableCell>
                            {scenarios.map(({ key }) => (
                              <TableCell className="font-mono tabular-nums" key={key}>
                                {formatUsd(holding.loss_scenarios[key])}
                              </TableCell>
                            ))}
                          </TableRow>
                        ))}
                      </TableBody>
                      <TableFooter>
                        <TableRow>
                          <TableCell>Total</TableCell>
                          <TableCell>—</TableCell>
                          <TableCell>—</TableCell>
                          <TableCell className="font-mono tabular-nums">{formatUsd(result.summary.total_stablecoin_exposure_usd)}</TableCell>
                          <TableCell className="font-mono tabular-nums">100.0%</TableCell>
                          {scenarios.map(({ key }) => (
                            <TableCell className="font-mono tabular-nums" key={key}>
                              {formatUsd(result.summary.portfolio_loss_scenarios[key])}
                            </TableCell>
                          ))}
                        </TableRow>
                      </TableFooter>
                    </Table>
                  </CardContent>
                </Card>
              </section>
            </>
          )}
        </div>
      ) : null}
    </>
  );
}
