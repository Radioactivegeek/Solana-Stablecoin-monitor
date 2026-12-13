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
const UNKNOWN_STATUS = "Unknown";

/** Verified public reserve, treasury, and custody addresses. Labels are display-only. */
const KNOWN_SOLANA_ACCOUNTS: Record<string, string> = {
  FWznbcNXWQuHTawe9RxvQ2LdCENssh12dsznf4RiouN5: "Kraken Custody Reserve",
  "8DfHuYFv7VQ6wgcGtVDN2vtFn5ezF52hHNtPWYcqm8hU": "Binance Custody Reserve 1",
  "5tzFkiKscXHK5ZXCGbXZxdw7gTjjD1mBwuoFbhUvuAi9": "Binance Hot Reserve",
  "7VHUFJHWu2CuExkJcJrzhQPJ2oygupTWkL2A2For4BmE": "Circle USDC Treasury Owner",
  FSxJ85FXVsXSr51SeWf9ciJWTcRnqKFSmBgRDeL3KyWw: "Circle USDC Pre-Mint Reserve",
  DnDyA9bAXqENBnLC8dCpyBmC7gMj4YvQY8WMgi5vqpgp: "Circle USDC Treasury Token Account",
};

const EXCHANGE_LABEL_PATTERNS = [
  "binance",
  "coinbase",
  "kraken",
  "bybit",
  "okx",
  "kucoin",
  "gate.io",
  "htx",
  "huobi",
  "bitfinex",
  "bitget",
  "mexc",
  "upbit",
  "bithumb",
  "crypto.com",
  "raydium",
  "orca",
  "meteora",
  "kamino",
  "jupiter",
  "drift",
  "lifinity",
  "phoenix",
  "serum",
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

interface RpcTokenAmount {
  amount?: unknown;
  decimals?: unknown;
  uiAmountString?: unknown;
}

interface RpcParsedTokenInfo {
  mint?: unknown;
  owner?: unknown;
  tokenAmount?: RpcTokenAmount;
}

interface RpcTokenAccount {
  account?: {
    owner?: unknown;
    data?: { parsed?: { info?: RpcParsedTokenInfo } };
  };
}

interface Holding {
  symbol: string;
  name: string;
  mint_address: string | null;
  token_balance: number;
  mark_price_usd: number;
  mark_price_source: "dex_observation" | "reference_fallback";
  mark_price_note: string | null;
  value_usd: number;
  portfolio_share_pct: number | null;
  peg_health_score: number | null;
  status: string;
  freshness: string;
  snapshot_age_sec: number | null;
  loss_scenarios: Record<string, number>;
}

interface TopHolderRow {
  rank: number;
  address_short: string;
  label: string | null;
  share_pct: number | null;
  is_exchange: boolean;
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

function rpcValue(result: unknown): unknown {
  if (typeof result !== "object" || result === null || !("value" in result)) return null;
  return (result as { value?: unknown }).value;
}

function tokenAmountToBalance(
  amount: RpcTokenAmount | undefined,
  expectedDecimals: number | null,
): number | null {
  const decimals = finiteNumber(amount?.decimals);
  if (decimals === null) return null;
  if (expectedDecimals !== null && decimals !== expectedDecimals) return null;

  const uiAmount = finiteNumber(amount?.uiAmountString);
  if (uiAmount !== null) return uiAmount;
  const rawAmount = finiteNumber(amount?.amount);
  return rawAmount === null ? null : rawAmount / 10 ** decimals;
}

function shortAddress(address: string): string {
  return address.length <= 10 ? address : `${address.slice(0, 4)}…${address.slice(-4)}`;
}

function holderSharePct(entry: Record<string, unknown>): number | null {
  const direct = finiteNumber(entry.percentage ?? entry.share_pct);
  if (direct !== null) return direct;
  const share = finiteNumber(entry.share);
  if (share === null) return null;
  return share <= 1 ? share * 100 : share;
}

function holderIsExchange(label: string | null, address: string): boolean {
  const resolved = label ?? KNOWN_SOLANA_ACCOUNTS[address] ?? null;
  if (!resolved) return false;
  const lowered = resolved.toLowerCase();
  return EXCHANGE_LABEL_PATTERNS.some((token) => lowered.includes(token));
}

const PUBLIC_RPC_ENDPOINTS = [
  "https://api.mainnet-beta.solana.com",
  "https://rpc.ankr.com/solana",
] as const;

class RpcUnavailableError extends Error {
  constructor() {
    super("RPC_UNAVAILABLE");
    this.name = "RpcUnavailableError";
  }
}

function rpcEndpointList(): string[] {
  const configured = process.env.SOLANA_RPC_URL?.trim();
  const endpoints = configured
    ? [configured, ...PUBLIC_RPC_ENDPOINTS]
    : [...PUBLIC_RPC_ENDPOINTS];
  return Array.from(new Set(endpoints));
}

async function solanaRpc(method: string, params: unknown[]): Promise<unknown> {
  const endpoints = rpcEndpointList();
  if (endpoints.length === 0) throw new Error("RPC_NOT_CONFIGURED");

  for (const rpcUrl of endpoints) {
    for (let attempt = 0; attempt < 2; attempt += 1) {
      try {
        const response = await fetch(rpcUrl, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }),
          signal: AbortSignal.timeout(12_000),
          cache: "no-store",
        });
        if (!response.ok) {
          const retryable = response.status === 429 || response.status >= 500;
          if (retryable && attempt === 0) continue;
          break;
        }
        const payload: unknown = await response.json();
        if (typeof payload !== "object" || payload === null || "error" in payload) {
          break;
        }
        return "result" in payload ? payload.result : null;
      } catch {
        if (attempt === 0) continue;
        break;
      }
    }
  }
  throw new RpcUnavailableError();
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
  const accounts: RpcTokenAccount[] = [];
  for (const programId of TOKEN_PROGRAMS) {
    const values = rpcValue(
      await solanaRpc("getTokenAccountsByOwner", [
        owner,
        { programId },
        { encoding: "jsonParsed", commitment: "confirmed" },
      ]),
    );
    if (!Array.isArray(values)) throw new Error("RPC_INVALID_RESPONSE");
    accounts.push(
      ...(values as RpcTokenAccount[]).filter(
        (account) => account.account?.owner === programId,
      ),
    );
  }
  return accounts;
}

async function getSolBalance(address: string): Promise<number | null> {
  try {
    const lamports = finiteNumber(
      rpcValue(await solanaRpc("getBalance", [address, { commitment: "confirmed" }])),
    );
    return lamports === null ? null : lamports / 1e9;
  } catch {
    return null;
  }
}

async function getParsedTokenAccount(
  address: string,
): Promise<{
  mint: string;
  owner: string | null;
  balance: number | null;
  decimals: number | null;
} | null> {
  const value = rpcValue(
    await solanaRpc("getAccountInfo", [
      address,
      { encoding: "jsonParsed", commitment: "confirmed" },
    ]),
  );
  if (typeof value !== "object" || value === null) return null;

  const parsed = (value as { data?: { parsed?: { type?: unknown; info?: RpcParsedTokenInfo } } })
    .data?.parsed;
  if (!parsed || parsed.type !== "account") return null;

  const mint = typeof parsed.info?.mint === "string" ? parsed.info.mint : null;
  if (!mint) return null;

  return {
    mint,
    owner: typeof parsed.info?.owner === "string" ? parsed.info.owner : null,
    balance: tokenAmountToBalance(parsed.info?.tokenAmount, null),
    decimals: finiteNumber(parsed.info?.tokenAmount?.decimals),
  };
}

function parseTopHolders(payload: unknown): TopHolderRow[] {
  const attributes =
    typeof payload === "object" && payload !== null && "data" in payload
      ? (payload as { data?: { attributes?: { holders?: unknown } } }).data?.attributes
      : undefined;
  const rows = attributes?.holders;
  if (!Array.isArray(rows)) return [];

  const holders: TopHolderRow[] = [];
  for (const [index, row] of rows.slice(0, 10).entries()) {
    if (typeof row !== "object" || row === null) continue;
    const entry = row as Record<string, unknown>;
    const address = typeof entry.address === "string" ? entry.address : null;
    if (!address) continue;

    const rawLabel = typeof entry.label === "string" && entry.label.trim()
      ? entry.label.trim()
      : null;
    const label = rawLabel ?? KNOWN_SOLANA_ACCOUNTS[address] ?? null;
    const rank = finiteNumber(entry.rank);

    holders.push({
      rank: rank === null ? index + 1 : Math.round(rank),
      address_short: shortAddress(address),
      label,
      share_pct: holderSharePct(entry),
      is_exchange: holderIsExchange(label, address),
    });
  }
  return holders;
}

async function requestTopHolders(
  baseUrl: string,
  mintAddress: string,
  headers: Record<string, string>,
): Promise<TopHolderRow[] | null> {
  try {
    const response = await fetch(
      `${baseUrl}/onchain/networks/solana/tokens/${encodeURIComponent(mintAddress)}/top_holders?holders=10`,
      {
        headers: { Accept: "application/json", ...headers },
        signal: AbortSignal.timeout(8_000),
        cache: "no-store",
      },
    );
    if (!response.ok) return null;
    return parseTopHolders(await response.json());
  } catch {
    return null;
  }
}

async function getTopHolders(
  symbol: string,
  mintAddress: string | null,
): Promise<{ symbol: string; holders: TopHolderRow[] }> {
  if (!mintAddress) return { symbol, holders: [] };

  const apiKey = process.env.COINGECKO_API_KEY?.trim();
  if (apiKey) {
    const proHolders = await requestTopHolders(
      "https://pro-api.coingecko.com/api/v3",
      mintAddress,
      { "x-cg-pro-api-key": apiKey },
    );
    if (proHolders !== null) return { symbol, holders: proHolders };

    const demoHolders = await requestTopHolders(
      "https://api.coingecko.com/api/v3",
      mintAddress,
      { "x-cg-demo-api-key": apiKey },
    );
    return { symbol, holders: demoHolders ?? [] };
  }

  const publicHolders = await requestTopHolders(
    "https://api.coingecko.com/api/v3",
    mintAddress,
    {},
  );
  return { symbol, holders: publicHolders ?? [] };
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
    const [assets, tokenAccounts, solBalance] = await Promise.all([
      getActiveAssets(),
      getWalletTokenAccounts(walletAddress),
      getSolBalance(walletAddress),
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

      const tokenBalance = tokenAmountToBalance(info?.tokenAmount, asset.decimals);
      if (tokenBalance === null || tokenBalance <= 0) continue;
      balances.set(asset.symbol, (balances.get(asset.symbol) ?? 0) + tokenBalance);
    }

    let accountType: "owner_wallet" | "token_account" = "owner_wallet";
    let parentOwner: string | null = null;

    if (balances.size === 0) {
      try {
        const parsedAccount = await getParsedTokenAccount(walletAddress);
        const asset = parsedAccount ? byMint.get(parsedAccount.mint) : undefined;
        if (
          parsedAccount
          && asset
          && parsedAccount.balance !== null
          && parsedAccount.balance > 0
          && parsedAccount.decimals === asset.decimals
        ) {
          balances.set(asset.symbol, parsedAccount.balance);
          accountType = "token_account";
          parentOwner = parsedAccount.owner;
        }
      } catch {
        // The owner scan already returned no tracked holdings; the profile reports them as absent.
      }
    }

    const latestBySymbol = new Map(assets.map((asset) => [asset.symbol, asset]));
    const holdings: Holding[] = [...balances.entries()].flatMap(([symbol, tokenBalance]) => {
      const asset = latestBySymbol.get(symbol);
      if (!asset) return [];
      const observation = getSnapshotFreshness(isoTime(asset.captured_at));
      const observedPrice = finiteNumber(asset.dex_price_usd);
      const useObservedPrice = observation.freshness !== "stale"
        && observedPrice !== null
        && observedPrice > 0;
      const price = useObservedPrice ? observedPrice : 1;
      const valueUsd = tokenBalance * price;
      const status = observation.freshness === "stale" ? UNKNOWN_STATUS : asset.status;
      const score = status === UNKNOWN_STATUS ? null : finiteNumber(asset.peg_health_score);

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
        portfolio_share_pct: null,
        peg_health_score: score,
        status,
        freshness: observation.freshness,
        snapshot_age_sec: observation.snapshot_age_sec,
        loss_scenarios: Object.fromEntries(
          SCENARIOS.map(({ label, rate }) => [label, valueUsd * rate]),
        ),
      }];
    });

    const rawTotalUsd = holdings.reduce((sum, holding) => sum + holding.value_usd, 0);
    const reserveHoldings = holdings.filter((holding) => {
      if (holding.value_usd < 10) return false;
      if (rawTotalUsd < 1_000) return true;
      return (holding.value_usd / rawTotalUsd) * 100 >= 0.1;
    });

    const totalExposureUsd = reserveHoldings.reduce((sum, holding) => sum + holding.value_usd, 0);
    for (const holding of reserveHoldings) {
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
    for (const holding of reserveHoldings) {
      if (holding.status in exposureByStatus) {
        exposureByStatus[holding.status as keyof typeof exposureByStatus] += holding.value_usd;
      } else {
        exposureByStatus.Unknown += holding.value_usd;
      }
    }
    const losses = Object.fromEntries(
      SCENARIOS.map(({ label }) => [
        label,
        reserveHoldings.reduce((sum, holding) => sum + (holding.loss_scenarios[label] ?? 0), 0),
      ]),
    );

    const accountLabel = KNOWN_SOLANA_ACCOUNTS[walletAddress]
      ?? (parentOwner ? KNOWN_SOLANA_ACCOUNTS[parentOwner] ?? null : null);

    const primaryHolding = reserveHoldings.reduce<Holding | null>(
      (largest, holding) => (
        largest === null || holding.value_usd > largest.value_usd ? holding : largest
      ),
      null,
    );
    const primarySymbol = primaryHolding?.symbol ?? "USDC";
    const primaryMint = primaryHolding?.mint_address
      ?? assets.find((asset) => asset.symbol === primarySymbol && asset.mint_address)?.mint_address
      ?? null;
    const topHolders = await getTopHolders(primarySymbol, primaryMint);

    return responseJson({
      holdings: reserveHoldings,
      account_profile: {
        address: walletAddress,
        label: accountLabel,
        account_type: accountType,
        parent_owner: parentOwner,
        sol_balance: solBalance,
        solscan_url: `https://solscan.io/account/${walletAddress}`,
      },
      top_holders: topHolders,
      summary: {
        total_stablecoin_exposure_usd: totalExposureUsd,
        watch_warning_critical_exposure_usd:
          exposureByStatus.Watch + exposureByStatus.Warning + exposureByStatus.Critical,
        exposure_by_status_usd: exposureByStatus,
        portfolio_loss_scenarios: losses,
        held_assets: reserveHoldings.length,
      },
      scanned_at: new Date().toISOString(),
    });
  } catch (error) {
    logApiFailure("/api/collateral-stress", error);
    if (error instanceof RpcUnavailableError) {
      return responseJson(
        { error: "Solana RPC rate-limited; please retry in a few seconds." },
        502,
      );
    }
    return responseJson(
      { error: "Collateral stress data is temporarily unavailable." },
      502,
    );
  }
}

