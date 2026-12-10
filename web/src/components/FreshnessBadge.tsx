import { formatSnapshotAge, type Freshness } from "@/lib/freshness";

export function FreshnessBadge({
  freshness,
  ageSeconds,
}: {
  freshness: Freshness;
  ageSeconds: number | null;
}) {
  const label = freshness === "fresh"
    ? "Fresh"
    : freshness === "delayed"
      ? `Delayed (cron jitter) · ${formatSnapshotAge(ageSeconds)}`
      : ageSeconds === null
        ? "Stale · no snapshot"
        : `Stale · ${formatSnapshotAge(ageSeconds)}`;

  return (
    <span className={`freshness-badge freshness-${freshness}`} aria-label={label}>
      <span className="freshness-dot" aria-hidden="true" />
      {label}
    </span>
  );
}
