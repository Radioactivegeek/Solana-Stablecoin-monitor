import type { HealthStatus } from "@/lib/data";
import { Badge } from "@/components/ui/badge";

const VARIANT_MAP: Record<HealthStatus, "normal" | "watch" | "warning" | "critical" | "unknown"> = {
  Normal: "normal",
  Watch: "watch",
  Warning: "warning",
  Critical: "critical",
  Unknown: "unknown",
};

const DOT_COLOR: Record<HealthStatus, string> = {
  Normal: "#34D399",
  Watch: "#F3A257",
  Warning: "#BB7125",
  Critical: "#F87171",
  Unknown: "#6E7681",
};

export function StatusBadge({ status }: { status: HealthStatus }) {
  return (
    <Badge variant={VARIANT_MAP[status]}>
      <span
        className="h-1.5 w-1.5 rounded-full shrink-0"
        style={{ backgroundColor: DOT_COLOR[status] }}
        aria-hidden="true"
      />
      {status}
    </Badge>
  );
}
