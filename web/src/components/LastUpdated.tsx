"use client";

import { useEffect, useState } from "react";
import { Activity } from "lucide-react";

export function LastUpdated() {
  const [snapshotAt, setSnapshotAt] = useState<string | null>(null);
  const [checkedAt, setCheckedAt] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    const refresh = async () => {
      try {
        const response = await fetch("/api/overview", { cache: "no-store" });
        if (!response.ok) throw new Error("Overview unavailable");
        const payload: { data_as_of?: string | null } = await response.json();
        if (active) {
          setSnapshotAt(payload.data_as_of ?? null);
          setFailed(false);
        }
      } catch {
        if (active) setFailed(true);
      } finally {
        if (active) setCheckedAt(new Date().toISOString());
      }
    };

    void refresh();
    const timer = window.setInterval(() => void refresh(), 30_000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  const clockLabel = (value: string | null) => {
    if (!value) return "unavailable";
    const date = new Date(value);
    if (!Number.isFinite(date.valueOf())) return "unavailable";
    return `${date.toLocaleTimeString("en-GB", {
      timeZone: "UTC",
      hour: "2-digit",
      minute: "2-digit",
    })} UTC`;
  };
  const checkLabel = checkedAt
    ? `${failed ? "Check failed" : "Checked"} ${clockLabel(checkedAt)}`
    : "Checking…";
  const snapshotLabel = `Snapshot ${clockLabel(snapshotAt)}`;

  return (
    <span className={`update-pill${failed ? " update-pill-muted" : ""}`} aria-live="polite">
      <Activity size={14} aria-hidden="true" />
      <span className="update-pill-copy">
        <span>{checkLabel}</span>
        <span>{snapshotLabel}</span>
      </span>
    </span>
  );
}
