"use client";

import { useEffect, useState } from "react";

function formatUtcClock(value: string | null): string | null {
  if (!value) return null;
  const date = new Date(value);
  if (!Number.isFinite(date.valueOf())) return null;
  return `${date.toLocaleTimeString("en-GB", {
    timeZone: "UTC",
    hour: "2-digit",
    minute: "2-digit",
  })} UTC`;
}

export function LastUpdated() {
  const [snapshotAt, setSnapshotAt] = useState<string | null>(null);
  const [assetCount, setAssetCount] = useState<number>(7);

  useEffect(() => {
    let active = true;
    const refresh = async () => {
      try {
        const response = await fetch("/api/overview", { cache: "no-store" });
        if (!response.ok) return;
        const payload = (await response.json()) as {
          data_as_of?: string | null;
          assets?: unknown[];
        };
        if (!active) return;
        setSnapshotAt(payload.data_as_of ?? null);
        if (Array.isArray(payload.assets) && payload.assets.length > 0) {
          setAssetCount(payload.assets.length);
        }
      } catch {
        // Keep the clean live badge fallback without surfacing transient error text.
      }
    };

    void refresh();
    const timer = window.setInterval(() => void refresh(), 30_000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  const updatedTime = formatUtcClock(snapshotAt);
  const statusLabel = updatedTime
    ? `Updated ${updatedTime}`
    : `Live · ${assetCount} Stablecoins`;

  return (
    <span className="update-pill" aria-live="polite">
      <span className="live-dot" aria-hidden="true" />
      <span>{statusLabel}</span>
    </span>
  );
}
