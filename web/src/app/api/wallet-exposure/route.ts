import { getDb } from "@/lib/db";
import { logApiFailure } from "@/lib/api-response";
import { getSnapshotFreshness } from "@/lib/freshness";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

const ATTRIBUTION = "Data by CoinGecko API";
const PRIVACY_NOTE = "Read-only reserve scan; the pasted public address is never stored or logged.";
const RATE_WINDOW_MS = 60_000;
const RATE_LIMIT = 15;
const MAX_RATE_LIMIT_CLIENTS = 10_000;
const TOKEN_PROGRAMS = [
  "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
  "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",
] as const;
const SCENARIOS = [
  { label: "-1%", rate: 0.01 },
  { label: "-3%", rate: 0.03 },
  { label: "-5%", rate: 0.05 },
  { label: "-10%", rate: 0.1 },
] as const;
const requestsByClient = new Map<string, number[]>();
let lastRateLimitSweep = 0;

interface AssetRow {
  symbol: string;
  name: string;
  mint_address: string | null;
  decimals: number | null;
  peg_health_score: number | string | null;
  status: string;
  dex_price_usd: number | string | null;
  captured_at: Date | string | null;
}

interface RpcTokenAccount {
  account?: {
    owner?: unknown;
    data?: {
      parsed?: {
        info?: {
          mint?: unknown;
          owner?: unknown;
          tokenAmount?: {
            amount?: unknown;
            decimals?: unknown;
            uiAmountString?: unknown;
          };
        };
      };
    };
  };
}

function responseJson(body: Record<string, unknown>, status = 200): Response {
  return Response.json(
    {
      ...body,
      attribution: ATTRIBUTION,
      privacy_note: PRIVACY_NOTE,
    },
    {
      status,
      headers: {
        "Cache-Control": "no-store, private, max-age=0",
        Pragma: "no-cache",
      },
    },
  );
}

function decodeBase58Length(value: string): number | null {
  const alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";
  if (!value || value.length > 44 || !/^[1-9A-HJ-NP-Za-km-z]+$/.test(value)) {
    return null;
  }

  const bytes: number[] = [0];
  for (const character of value) {
    let carry = alphabet.indexOf(character);
    if (carry < 0) return null;
    for (let index = 0; index < bytes.length; index += 1) {
      carry += bytes[index] * 58;
      bytes[index] = carry & 0xff;
      carry >>= 8;
    }
    while (carry > 0) {
      bytes.push(carry & 0xff);
      carry >>= 8;
    }
  }

  const leadingZeroes = value.match(/^1*/)?.[0].length ?? 0;
  const significantBytes = bytes.length === 1 && bytes[0] === 0 ? 0 : bytes.length;
  return leadingZeroes + significantBytes;
}

function validAddress(value: unknown): value is string {
  if (typeof value !== "string") return false;
  return decodeBase58Length(value.trim()) === 32;
}

function clientKey(request: Request): string {
  const direct = request.headers.get("x-real-ip")?.trim();
  if (direct) return direct;
  const forwarded = request.headers.get("x-forwarded-for")?.split(",")[0]?.trim();
  return forwarded || "unknown";
}

function consumeRateLimit(key: string, now = Date.now()): {
  allowed: boolean;
  retryAfterSeconds: number;
} {
  if (now - lastRateLimitSweep >= RATE_WINDOW_MS) {
    for (const [client, timestamps] of requestsByClient) {
      if (timestamps.every((timestamp) => now - timestamp >= RATE_WINDOW_MS)) {
        requestsByClient.delete(client);
      }
    }
    lastRateLimitSweep = now;
  }
  if (!requestsByClient.has(key) && requestsByClient.size >= MAX_RATE_LIMIT_CLIENTS) {
    return { allowed: false, retryAfterSeconds: 60 };
  }

  const active = (requestsByClient.get(key) ?? []).filter(
    (timestamp) => now - timestamp < RATE_WINDOW_MS,
  );
  if (active.length >= RATE_LIMIT) {
    requestsByClient.set(key, active);
    return {
      allowed: false,
      retryAfterSeconds: Math.max(1, Math.ceil((active[0] + RATE_WINDOW_MS - now) / 1000)),
    };
  }
  active.push(now);
  requestsByClient.set(key, active);
  return { allowed: true, retryAfterSeconds: 0 };
}

function finiteNumber(value: unknown): number | null {
  if (typeof value !== "number" && typeof value !== "string") return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function isoTime(value: Date | string | null): string | null {
  if (value === null) return null;
  const parsed = value instanceof Date ? value : new Date(value);
  return Number.isNaN(parsed.valueOf()) ? null : parsed.toISOString();
}

async function getActiveAssets(): Promise<AssetRow[]> {
  const db = getDb();
  return db<AssetRow[]>`
    SELECT s.symbol, s.name, s.mint_address, s.decimals,
      snap.peg_health_score, COALESCE(snap.status, 'Unknown') AS status,
      snap.dex_price_usd, snap.captured_at
    FROM stablecoins s
    LEFT JOIN LATERAL (
      SELECT peg_health_score, status, dex_price_usd, captured_at
      FROM asset_snapshots
      WHERE stablecoin_id = s.id
        AND jsonb_exists(signal_scores_json, 'protocol_parameters')
      ORDER BY captured_at DESC
      LIMIT 1
    ) snap ON TRUE
    WHERE s.is_active = TRUE
    ORDER BY s.symbol
  `;
}

async function getWalletTokenAccounts(owner: string): Promise<RpcTokenAccount[]> {
  const rpcUrl = process.env.SOLANA_RPC_URL || "https://api.mainnet-beta.solana.com";
  if (!rpcUrl) throw new Error("RPC_NOT_CONFIGURED");

  const accounts: RpcTokenAccount[] = [];
  for (const programId of TOKEN_PROGRAMS) {
    const response = await fetch(rpcUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        jsonrpc: "2.0",
        id: 1,
        method: "getTokenAccountsByOwner",
        params: [
          owner,
          { programId },
          { encoding: "jsonParsed", commitment: "confirmed" },
        ],
      }),
      signal: AbortSignal.timeout(12_000),
      cache: "no-store",
    });
    if (!response.ok) throw new Error("RPC_HTTP_ERROR");
    const payload: unknown = await response.json();
    if (typeof payload !== "object" || payload === null || "error" in payload) {
      throw new Error("RPC_INVALID_RESPONSE");
    }
    const result = "result" in payload ? payload.result : null;
    const values = typeof result === "object" && result !== null && "value" in result
      ? result.value
      : null;
    if (!Array.isArray(values)) throw new Error("RPC_INVALID_RESPONSE");
    accounts.push(
      ...(values as RpcTokenAccount[]).filter(
        (account) => account.account?.owner === programId,
      ),
    );
  }
  return accounts;
}

export async function POST(request: Request): Promise<Response> {
  const limit = consumeRateLimit(clientKey(request));
  if (!limit.allowed) {
    const response = responseJson({ error: "Rate limit exceeded. Try again shortly." }, 429);
    response.headers.set("Retry-After", String(limit.retryAfterSeconds));
    return response;
  }

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return responseJson({ error: "Request body must be valid JSON." }, 400);
  }

  const address = typeof body === "object" && body !== null && "address" in body
    ? body.address
    : null;
  if (!validAddress(address)) {
    return responseJson({ error: "Enter a valid 32-byte Base58 Solana address." }, 400);
  }
  const walletAddress = address.trim();

  try {
    const [assets, tokenAccounts] = await Promise.all([
      getActiveAssets(),
      getWalletTokenAccounts(walletAddress),
    ]);
    const byMint = new Map(
      assets
        .filter((asset) => asset.mint_address && asset.decimals !== null)
        .map((asset) => [asset.mint_address!, asset]),
    );
    const balances = new Map<string, number>();

    for (const tokenAccount of tokenAccounts) {
      const info = tokenAccount.account?.data?.parsed?.info;
      const mint = info?.mint;
      const asset = typeof mint === "string" ? byMint.get(mint) : undefined;
      if (!asset || info?.owner !== walletAddress) continue;

      const amount = info.tokenAmount;
      const decimals = finiteNumber(amount?.decimals);
      if (decimals === null || decimals !== asset.decimals) continue;

      const uiAmount = finiteNumber(amount?.uiAmountString);
      const rawAmount = finiteNumber(amount?.amount);
      const tokenBalance = uiAmount ?? (
        rawAmount !== null ? rawAmount / (10 ** decimals) : null
      );
      if (tokenBalance === null || tokenBalance <= 0) continue;
      balances.set(
        asset.symbol,
        (balances.get(asset.symbol) ?? 0) + tokenBalance,
      );
    }

    const latestBySymbol = new Map(assets.map((asset) => [asset.symbol, asset]));
    const holdings = [...balances.entries()].flatMap(([symbol, tokenBalance]) => {
      const asset = latestBySymbol.get(symbol);
      if (!asset) return [];
      const capturedAt = isoTime(asset.captured_at);
      const observation = getSnapshotFreshness(capturedAt);
      const observedPrice = finiteNumber(asset.dex_price_usd);
      const useObservedPrice = observation.freshness !== "stale"
        && observedPrice !== null
        && observedPrice > 0;
      const price = useObservedPrice ? observedPrice : 1;
      const valueUsd = tokenBalance * price;
      const status = observation.freshness === "stale"
        ? "Unknown"
        : asset.status;
      const score = status === "Unknown"
        ? null
        : finiteNumber(asset.peg_health_score);

      return [{
        symbol,
        name: asset.name,
        mint_address: asset.mint_address,
        token_balance: tokenBalance,
        mark_price_usd: price,
        mark_price_source: useObservedPrice ? "dex_observation" : "reference_fallback",
        mark_price_note: useObservedPrice
          ? null
          : "DEX price unavailable or stale; using the clearly labelled $1.00 reference value.",
        value_usd: valueUsd,
        portfolio_share_pct: null as number | null,
        peg_health_score: score,
        status,
        freshness: observation.freshness,
        snapshot_age_sec: observation.snapshot_age_sec,
        loss_scenarios: Object.fromEntries(
          SCENARIOS.map(({ label, rate }) => [label, valueUsd * rate]),
        ),
      }];
    });

    const totalExposureUsd = holdings.reduce((sum, holding) => sum + holding.value_usd, 0);
    for (const holding of holdings) {
      holding.portfolio_share_pct = totalExposureUsd > 0
        ? (holding.value_usd / totalExposureUsd) * 100
        : null;
    }

    const exposureByStatus = {
      Normal: 0,
      Watch: 0,
      Warning: 0,
      Critical: 0,
      Unknown: 0,
    };
    for (const holding of holdings) {
      if (holding.status in exposureByStatus) {
        exposureByStatus[holding.status as keyof typeof exposureByStatus] += holding.value_usd;
      } else {
        exposureByStatus.Unknown += holding.value_usd;
      }
    }
    const losses = Object.fromEntries(
      SCENARIOS.map(({ label }) => [
        label,
        holdings.reduce((sum, holding) => sum + Number(holding.loss_scenarios[label]), 0),
      ]),
    );

    return responseJson({
      holdings,
      summary: {
        total_stablecoin_exposure_usd: totalExposureUsd,
        watch_warning_critical_exposure_usd:
          exposureByStatus.Watch + exposureByStatus.Warning + exposureByStatus.Critical,
        exposure_by_status_usd: exposureByStatus,
        portfolio_loss_scenarios: losses,
        held_assets: holdings.length,
      },
      scanned_at: new Date().toISOString(),
    });
  } catch (error) {
    logApiFailure("/api/collateral-stress", error);
    return responseJson(
      { error: "Collateral stress data is temporarily unavailable." },
      502,
    );
  }
}
