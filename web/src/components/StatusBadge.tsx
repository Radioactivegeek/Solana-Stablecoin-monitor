import type { HealthStatus } from "@/lib/data";
import { statusClass } from "@/lib/format";

export function StatusBadge({ status }: { status: HealthStatus }) {
  return (
    <span className={`status-badge ${statusClass(status)}`}>
      <span className="status-dot" aria-hidden="true" />
      {status}
    </span>
  );
}
