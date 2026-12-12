import type { HealthStatus } from "@/lib/data";

function groupThousands(fixed: string): string {
  const [integerPart, fractionPart] = fixed.split(".");
  const grouped = integerPart.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return fractionPart === undefined ? grouped : `${grouped}.${fractionPart}`;
}

export function formatUsd(value: number | null, digits = 2): string {
  if (value === null || !Number.isFinite(value)) return "—";
  const sign = value < 0 ? "-" : "";
  return `${sign}$${groupThousands(Math.abs(value).toFixed(digits))}`;
}

export function formatPrice(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return "—";
  return `$${value.toFixed(6)}`;
}

export function formatPercent(value: number | null, digits = 2): string {
  if (value === null || !Number.isFinite(value)) return "—";
  return `${value.toFixed(digits)}%`;
}

export function formatBps(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return "—";
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(2)} bps`;
}

export function formatCompactUsd(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return "—";
  const magnitude = Math.abs(value);
  const sign = value < 0 ? "-" : "";
  if (magnitude >= 1e9) return `${sign}$${(magnitude / 1e9).toFixed(2)}B`;
  if (magnitude >= 1e6) return `${sign}$${(magnitude / 1e6).toFixed(2)}M`;
  if (magnitude >= 1e3) return `${sign}$${(magnitude / 1e3).toFixed(2)}K`;
  return `${sign}$${magnitude.toFixed(2)}`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function pad2(value: number): string {
  return value < 10 ? `0${value}` : `${value}`;
}

/** Deterministic UTC formatter so SSR and hydration always render identical text. */
export function formatDateTime(value: string | null): string {
  if (!value) return "Unavailable";
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return "Unavailable";
  return `${pad2(date.getUTCDate())} ${MONTHS[date.getUTCMonth()]} ${date.getUTCFullYear()}, ${pad2(date.getUTCHours())}:${pad2(date.getUTCMinutes())} UTC`;
}

/** Compact deterministic UTC tick label for charts. */
export function formatUtcTick(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return "—";
  return `${pad2(date.getUTCDate())} ${MONTHS[date.getUTCMonth()]}, ${pad2(date.getUTCHours())}:${pad2(date.getUTCMinutes())}`;
}

/** Short deterministic UTC date, e.g. "12 Dec". */
export function formatShortDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return "—";
  return `${pad2(date.getUTCDate())} ${MONTHS[date.getUTCMonth()]}`;
}

/** Deterministic integer grouping without locale-dependent Intl calls. */
export function formatCount(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return "—";
  return groupThousands(Math.trunc(value).toString());
}

export function statusClass(status: HealthStatus): string {
  return `status-${status.toLowerCase()}`;
}

export function humanizeSignalName(name: string): string {
  const names: Record<string, string> = {
    peg_stability: "Peg stability",
    exit_depth: "Exit depth & slippage",
    liquidity_health: "Liquidity health",
    sell_pressure: "Sell pressure",
    holder_risk: "Holder risk",
    cross_pool_spread: "Cross-pool spread",
    liquidity_contraction: "Liquidity contraction (24h)",
    holder_concentration: "Holder concentration",
    price_deviation: "Price deviation",
    pool_skew: "Pool skew",
    liquidity_drop: "Liquidity drop (24h)",
    oracle_health: "Oracle health",
  };
  return names[name] ?? name.replaceAll("_", " ");
}
