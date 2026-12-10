export type Freshness = "fresh" | "delayed" | "stale";

export interface SnapshotFreshness {
  freshness: Freshness;
  snapshot_age_sec: number | null;
}

const FRESH_LIMIT_SEC = 20 * 60;
const DELAYED_LIMIT_SEC = 60 * 60;
export const FUTURE_TIMESTAMP_TOLERANCE_SEC = 60;

export function getSnapshotFreshness(
  capturedAt: string | Date | null,
  now = Date.now(),
): SnapshotFreshness {
  if (capturedAt === null) {
    return { freshness: "stale", snapshot_age_sec: null };
  }

  const timestamp = capturedAt instanceof Date
    ? capturedAt.valueOf()
    : new Date(capturedAt).valueOf();
  if (!Number.isFinite(timestamp)) {
    return { freshness: "stale", snapshot_age_sec: null };
  }
  if (timestamp > now + FUTURE_TIMESTAMP_TOLERANCE_SEC * 1000) {
    return { freshness: "stale", snapshot_age_sec: null };
  }

  const ageSeconds = Math.max(0, (now - timestamp) / 1000);
  return {
    freshness: ageSeconds <= FRESH_LIMIT_SEC
      ? "fresh"
      : ageSeconds <= DELAYED_LIMIT_SEC
        ? "delayed"
        : "stale",
    snapshot_age_sec: Math.floor(ageSeconds),
  };
}

export function formatSnapshotAge(ageSeconds: number | null): string {
  if (ageSeconds === null) return "age unavailable";
  if (ageSeconds < 60) return `${ageSeconds}s old`;

  const hours = Math.floor(ageSeconds / 3600);
  const minutes = Math.floor((ageSeconds % 3600) / 60);
  const seconds = ageSeconds % 60;
  if (hours > 0) return `${hours}h ${minutes}m ${seconds}s old`;
  return `${minutes}m ${seconds}s old`;
}
