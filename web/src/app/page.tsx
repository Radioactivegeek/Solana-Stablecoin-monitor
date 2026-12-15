import { ShieldAlert } from "lucide-react";
import {
  OverviewInteractive,
  type OverviewAlertView,
  type OverviewAssetView,
} from "@/components/OverviewInteractive";
import {
  getOverviewData,
  getOverviewPriceHistories,
  type HealthStatus,
  type JsonRecord,
} from "@/lib/data";

export const dynamic = "force-dynamic";

const severityOrder: Record<HealthStatus, number> = {
  Critical: 0,
  Warning: 1,
  Watch: 2,
  Unknown: 3,
  Normal: 4,
};

const TOKEN_2022_SYMBOLS = new Set(["PYUSD", "USDG"]);

function getProtocolGuardrailLabel(
  status: HealthStatus,
  freshness: string,
  signals: JsonRecord,
): string {
  if (freshness === "stale") return "Source stale · evidence Unknown";
  const parameters = signals.protocol_parameters;
  if (typeof parameters === "object" && parameters !== null && !Array.isArray(parameters)) {
    const action = (parameters as JsonRecord).guardrail_action;
    if (typeof action === "string" && action) return action;
  }
  const guidance = signals.protocol_risk_guidance;
  if (typeof guidance === "object" && guidance !== null && !Array.isArray(guidance)) {
    const label = (guidance as JsonRecord).summary_label;
    if (typeof label === "string" && label) return label;
  }
  return status === "Unknown" ? "Guardrail evidence unavailable" : "Baseline parameters";
}

export default async function OverviewPage() {
  let overview: Awaited<ReturnType<typeof getOverviewData>> | null = null;
  let histories: Awaited<ReturnType<typeof getOverviewPriceHistories>> = {};

  try {
    [overview, histories] = await Promise.all([
      getOverviewData(),
      getOverviewPriceHistories().catch(() => ({})),
    ]);
  } catch {
    overview = null;
  }

  if (!overview) {
    return (
      <main className="workspace">
        <header className="page-heading">
          <div>
            <span className="hero-eyebrow">SOLANA RISK &amp; LIQUIDITY TERMINAL</span>
            <h1 style={{ color: "#3B82F6" }}>Stablescene</h1>
            <p className="hero-subtitle">
              <span className="hero-subtitle-lead">Live six-pillar peg stability, exit-depth, liquidity, and flow guardrails</span>{" "}
              <span className="hero-subtitle-muted">for Solana lending protocols and stablecoin issuers.</span>
            </p>
          </div>
        </header>
        <div className="panel error-panel" role="status">
          <ShieldAlert size={20} aria-hidden="true" />
          <div>
            <strong>Live overview is unavailable</strong>
            <p>Database data could not be loaded. No status or price is inferred while the source is unavailable.</p>
          </div>
        </div>
      </main>
    );
  }

  const sortedAssets: OverviewAssetView[] = [...overview.assets]
    .sort((a, b) => {
      const severityDiff = severityOrder[a.status] - severityOrder[b.status];
      if (severityDiff !== 0) return severityDiff;
      const scoreA = a.score ?? -1;
      const scoreB = b.score ?? -1;
      return scoreA - scoreB;
    })
    .map((asset) => ({
      symbol: asset.symbol,
      name: asset.name,
      token_standard: TOKEN_2022_SYMBOLS.has(asset.symbol) ? "Token-2022" : "SPL",
      dex_price_usd: asset.dex_price_usd,
      deviation_bps: asset.deviation_bps,
      total_liquidity_usd: asset.total_liquidity_usd,
      liquidity_24h_change_pct: asset.liquidity_24h_change_pct,
      exit_depth_2pct_usd: asset.exit_depth_2pct_usd,
      slippage_10m_pct: asset.slippage_10m_pct,
      persistence_1h_pct: asset.persistence_1h_pct,
      sell_pressure_ratio: asset.sell_pressure_ratio,
      recommended_supply_cap_usd: asset.recommended_supply_cap_usd,
      suggested_max_ltv_pct: asset.suggested_max_ltv_pct,
      suggested_liquidation_threshold_pct: asset.suggested_liquidation_threshold_pct,
      worst_pool_dominance_pct: asset.worst_pool_dominance_pct,
      volatility_24h_pct: asset.volatility_24h_pct,
      score: asset.score,
      status: asset.status,
      guardrail_label: getProtocolGuardrailLabel(
        asset.status,
        asset.freshness,
        asset.signal_scores_json,
      ),
    }));

  const rawLatest = overview.recent_alerts[0] ?? null;
  const latestAlert: OverviewAlertView | null = rawLatest
    ? {
        id: rawLatest.id,
        symbol: rawLatest.symbol,
        triggered_at: rawLatest.triggered_at,
        new_status: rawLatest.new_status,
        peg_health_score: rawLatest.peg_health_score,
        trigger_reason: rawLatest.trigger_reason,
      }
    : null;

  return (
    <main className="workspace">
      <header className="page-heading">
        <div>
          <span className="hero-eyebrow">SOLANA RISK &amp; LIQUIDITY TERMINAL</span>
          <h1 style={{ color: "#3B82F6" }}>Stablescene</h1>
          <p className="hero-subtitle">
            <span className="hero-subtitle-lead">Live six-pillar peg stability, exit-depth, liquidity, and flow guardrails</span>{" "}
            <span className="hero-subtitle-muted">for Solana lending protocols and stablecoin issuers.</span>
          </p>
        </div>
      </header>

      <OverviewInteractive
        assets={sortedAssets}
        histories={histories}
        latestAlert={latestAlert}
      />

      <p className="attribution-line">
        Data by CoinGecko API <span>·</span> Gauntlet / Chaos Labs–aligned six-pillar model
      </p>
    </main>
  );
}
