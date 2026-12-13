"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import type { HealthStatus } from "@/lib/data";

interface TickerAsset {
  symbol: string;
  dex_price_usd: number | null;
  deviation_bps: number | null;
  status: HealthStatus;
}

const DEFAULT_SYMBOLS = ["USDC", "USDT", "PYUSD", "USDS", "USDG", "USDe", "USD1"];

const STATUS_DOT: Record<HealthStatus, string> = {
  Normal: "#34D399",
  Watch: "#F3A257",
  Warning: "#BB7125",
  Critical: "#F87171",
  Unknown: "#6E7681",
};

export function MarketTicker() {
  const [assets, setAssets] = useState<TickerAsset[]>(
    DEFAULT_SYMBOLS.map((symbol) => ({
      symbol,
      dex_price_usd: null,
      deviation_bps: null,
      status: "Unknown",
    })),
  );

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const res = await fetch("/api/overview", { cache: "no-store" });
        if (!res.ok) return;
        const payload = (await res.json()) as { assets?: TickerAsset[] };
        if (!active || !Array.isArray(payload.assets) || payload.assets.length === 0) return;
        const bySymbol = new Map(payload.assets.map((item) => [item.symbol, item]));
        const ordered: TickerAsset[] = [];
        for (const sym of DEFAULT_SYMBOLS) {
          const found = bySymbol.get(sym);
          if (found) ordered.push(found);
        }
        for (const item of payload.assets) {
          if (!DEFAULT_SYMBOLS.includes(item.symbol)) ordered.push(item);
        }
        setAssets(ordered);
      } catch {
        // Retain current ticker display on transient fetch failure.
      }
    };
    void load();
    const timer = window.setInterval(() => void load(), 30_000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  return (
    <div className="ticker-strip" aria-label="Live stablecoin market ticker">
      <div className="ticker-inner">
        {assets.map((asset) => {
          const bps = asset.deviation_bps;
          const bpsText =
            bps === null
              ? "—"
              : `${bps >= 0 ? "+" : ""}${bps.toFixed(1)} bps`;
          const bpsClass =
            bps === null
              ? "text-muted-foreground"
              : Math.abs(bps) >= 60
                ? "text-[#F87171]"
                : Math.abs(bps) >= 25
                  ? "text-[#F3A257]"
                  : "text-[#34D399]";

          return (
            <Link
              key={asset.symbol}
              href={`/assets/${encodeURIComponent(asset.symbol)}`}
              className="ticker-item"
            >
              <span
                className="ticker-dot"
                style={{ backgroundColor: STATUS_DOT[asset.status] }}
                aria-hidden="true"
              />
              <span className="ticker-symbol">{asset.symbol}</span>
              <span className="ticker-price">
                {asset.dex_price_usd === null ? "—" : `$${asset.dex_price_usd.toFixed(4)}`}
              </span>
              <span className={`ticker-bps ${bpsClass}`}>{bpsText}</span>
            </Link>
          );
        })}
      </div>
    </div>
  );
}
