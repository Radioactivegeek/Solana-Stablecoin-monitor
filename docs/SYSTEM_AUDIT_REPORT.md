# Solana Stablecoin Peg-Health Monitor — System Audit Report

## Audit scope and evidence

This report describes the implementation found in `collector/`, `web/`, `.github/`, `docs/`, `DESIGN.md`, and `README.md`; it does not treat the specifications as proof that a feature is implemented. Evidence includes source/configuration review, a read-only Supabase count/status query sampled at **2026-12-08 15:19:52 UTC**, and read-only public Solana RPC checks of the seven registered mint accounts and two labelled demo wallets. RPC checks disclose no wallet balances. The repository scan covered **129 tracked files**. No application code, tests, environment files, or database rows were changed.

No test suite, linter, build, live web-server smoke test, production deployment check, or penetration test was run as part of this read-only audit. Live data and RPC observations are point-in-time evidence and can change.

### Executive summary

The product has a credible end-to-end read-only foundation, attribution, null-preserving score logic, both Solana token programs, and clear UI limitations. Release confidence is held back by one material aggregation issue, a pool-skew hysteresis key mismatch, unavailable Pyth evidence, and price-only replay cases that necessarily have no score. **Severity count: P0 0, P1 5, P2 9, P3 0.** The top three fixes are to exclude volatile pools from asset-level peg aggregation, correct/test pool-skew recovery, and make live Pyth coverage or its absence explicit before claiming multi-signal live monitoring.

### Audit health score

| Dimension | Score | Key finding |
|---|---:|---|
| Accessibility | 3/4 (follow-up hardening applied) | Mobile navigation now has a labelled landmark and route state; charts expose tabular alternatives. No separate assistive-technology audit was run. |
| Performance | 3/4 | Bounded database history and short HTTP cache; no measured browser performance run, and the dashboard does not refresh its data automatically. |
| Theming | 3/4 | Coherent OKLCH token system; some component-level chart colors are derived inline and need continued consistency review. |
| Responsive design | 3/4 (follow-up hardening applied) | Navigation and example-wallet controls now meet 44px minimum height; a visual breakpoint review remains unperformed. |
| Anti-patterns | 4/4 | Restrained, purpose-led dark terminal; no gradient text, decorative glass cards, or oversized marketing hero treatment found. |
| **Total** | **16/20 — Good** | Fix data-integrity and alert-recovery issues before relying on this as an operational risk dashboard. |

## 1. Purpose, target users, and honest boundaries

**Purpose / pitch:** A read-only Solana stablecoin monitor combines CoinGecko Onchain observations, verified pool-reserve evidence, and optional Pyth/RPC checks to flag observable peg-health or liquidity stress within the collector polling interval.

Multi-signal observation is more informative than a single price alert: a DEX price can remain close to $1 while stable-pair reserves become one-sided, tracked liquidity drops, the oracle diverges or goes stale, or holder concentration changes. The implementation presents five weighted signals and their availability. It does not claim that these observations establish solvency or prove a cause.

| User | Concrete value implemented |
|---|---|
| Stablecoin issuers | Seven-asset overview, freshness/status context, reserve stress sensitivities, and an exportable weekly protocol-risk brief. |
| Lending/borrowing protocols, vault curators, and risk analysts | Asset-level evidence and history, pool composition, oracle and holder context, economic guardrail prompts, and visible reserve/source coverage gaps. |
| Peg/depeg scenario analysts | Multi-signal status, replay episodes, evidence coverage, and explicit limits on historical and synthetic evidence. |

The UI, alert text, replay caveats, and README frame this as an informational monitor. It does **not** detect exploits, insure users, guarantee sub-minute or immediate detection, prevent losses, custody assets, connect a wallet, sign, submit transactions, or move funds. The wallet flow is a read-only public-account query. Unknown or unavailable evidence is not a measured Normal state.

## 2. End-to-end runtime lifecycle

### Scheduler, runner, and timestamps

`.github/workflows/collect.yml` is the tracked scheduler: `*/10 * * * *` plus manual `workflow_dispatch`, on `ubuntu-latest`, with Python **3.12** and an eight-minute job timeout. It injects server-side GitHub secrets and runs the collector. No `cron-job.org` configuration is tracked; therefore the documented/requested external 15-minute trigger cannot be confirmed from this repository. Ten-minute GitHub cron is a target, not a guarantee of start time.

`collect.py` records the actual UTC `started_at` at process entry and `completed_at` at exit and stores them in `collector_runs`. The live sample had 39 rows: 38 `partial`, one `failed`, zero `succeeded`. Observed run durations averaged about **33.55 seconds**, median **34.43 seconds**; that is sampled runtime, not a fixed contract. Actual timestamps, not the cron expression, are the evidence for cadence.

### One collector run, in source order

1. Load configuration/environment and initialize run context; capture actual start time.
2. Connect to Supabase through the session pooler and insert a `running` record.
3. Use CoinGecko Onchain requests: one batched token-price request, seven token-info requests, seven top-holder requests, and one pool-detail request for each of 18 unique configured pool addresses (normally **33 requests/run**, before retries).
4. Read Helius pool-vault owners and reserve accounts. The sampled logs show 36 `getTokenAccountsByOwner` requests (two token programs × 18 unique pools) plus a batched `getMultipleAccounts` call. Reserves are not substituted from an alternate source when vault resolution fails.
5. Request Pyth Hermes observations for configured feeds. On the sampled live period these calls were not usable because the required API key was not configured in the collector environment.
6. Query prior asset/pool/holder snapshots and history required by scoring; calculate signal observations, score/status, and hysteresis.
7. Persist sanitized raw request metadata and the asset/pool/holder observations in a database transaction.
8. Evaluate alert eligibility from consecutive snapshots, persist eligible alert transitions, then dispatch Telegram/Discord if configured and update channel delivery state.
9. Record run completion time and status. Errors or partial-source coverage remain visible in run status rather than being represented as a clean successful run.

The ordering above is the observed collector path; it is not evidence that each source returns usable values on every run. The current sample had 1,254 CoinGecko HTTP-200 log entries, 1,406 Helius HTTP-200 entries, and 38 Pyth `PYTH_API_KEY_not_configured` entries.

### Database pooler split

The collector and migrations use `DATABASE_URL_SESSION`, SSL, IPv4 Shared Pooler **session mode, port 5432**. Next.js server code uses `DATABASE_URL`, SSL, IPv4 Shared Pooler **transaction mode, port 6543**, with `prepare: false` for PgBouncer compatibility. Source uses parameterized SQL and projects database records into response DTOs. `pool_vaults.json` is a local tracked registry artifact; the database does not have vault-resolution columns in `pools`.

### Next.js serving, caching, and visitor updates

The data pages and API handlers use Next.js App Router dynamic rendering (`dynamic = "force-dynamic"` where explicitly declared). This makes route code execute at request time; it does not disable intermediary HTTP caching. Shared API helpers set `Cache-Control: public, s-maxage=30, stale-while-revalidate=60`. Errors returned through that helper receive the same cache policy. `/api/brief` and wallet responses instead specify private/no-store policies.

The dashboard reads current data from Supabase on a page/API request; collector runs update those rows without a redeploy. However, the `LastUpdated` component polls `/api/overview` every 30 seconds only to refresh the header timestamp. It does not refresh the server-rendered overview metrics/cards; users need a page refresh/navigation to see updated measurements. `/api/replays` is also dynamic as a handler but serves a bundled JSON file; it does not regenerate replay cases per request.

## 3. Data sources, endpoints, live registry, and database inventory

### External source matrix

| Source / endpoint | Method and cadence | Fields consumed / retained | Missing, error, or fallback behavior |
|---|---|---|---|
| CoinGecko Onchain `GET /onchain/simple/networks/solana/token_price/{comma-separated-mints}` | GET; one batched request per collector run | Token-price map keyed by mint; parsed in the client. The current collection/scoring path does not use this response as a substitute for missing pool prices. | Bounded retries for transient errors; invalid/unavailable values remain null. API key stays server-side; endpoint logs are sanitized. |
| CoinGecko `GET /onchain/networks/solana/tokens/{mint}/info` | GET; seven requests/run | Token attributes, including mint/freeze authority indicators where returned. Parsed flags are not the source of the current mint account owner/program check. | Missing fields remain unknown; no authority state is inferred from a missing response. |
| CoinGecko `GET /onchain/networks/solana/tokens/{mint}/top_holders` | GET; seven requests/run | Holder percentage values; derives top-10 share and comparable delta. Holder account identifiers are not retained in sanitized payloads. | Unusable or missing holder evidence means null/unavailable, not zero concentration. |
| CoinGecko `GET /onchain/networks/solana/pools/{pool}?include=base_token,quote_token,dex` | GET; 18 unique pool addresses/run | Pool identity, base/quote token identity, DEX, USD price/liquidity and 24-hour volume fields when returned. | Invalid or absent fields remain null. Pool detail data does not itself supply verified reserve amounts; reserve decoding uses Helius. |
| CoinGecko `GET /onchain/networks/solana/pools/{pool}/ohlcv/hour` | GET; manual replay build, not each scheduled run | `ohlcv_list` timestamp, OHLC, and volume; records real hourly observations and uses close for score input. | Malformed/missing candles are skipped; no synthetic candles or missing values are filled. Request logs are not persisted by the replay builder. |
| CoinGecko top-pools `GET /onchain/networks/solana/tokens/{mint}/pools` | **No current production call found** | Static registry contains candidate pool associations, but collector does not discover them dynamically. | Not applicable; docs/README references to endpoint describe discovery/probing, not this run path. |
| CoinGecko megafilter | **No current production call found** | None. | Not applicable. |
| Helius Solana JSON-RPC `getTokenAccountsByOwner` (`jsonParsed`) and `getMultipleAccounts` | POST JSON-RPC; pool vault verification each collector run; wallet endpoint makes two owner calls per scan, one per token program | Token account owner, mint, raw amount/decimals; account data/owner for configured pool vaults; decimals-adjusted reserve amounts. | Timeouts, malformed JSON-RPC, missing accounts, or unresolved vaults remain unavailable. No fallback fabricates reserves. |
| Pyth Hermes `/v2/updates/price/latest` | GET; configured feed batch per run | Parsed feed id, price/exponent, confidence, and publish time/age. | Missing key, 401/403, timeout, malformed, or stale data makes Oracle Health unavailable; it does not make an otherwise valid DEX observation Unknown by itself. |
| Telegram Bot API `/bot{token}/sendMessage` | POST; only when an eligible alert is emitted and credentials are configured | Sends `chat_id`, message text, and `disable_web_page_preview`; reads HTTP 200 and JSON `ok === true` as delivery success. | Missing credentials returns false; non-200, malformed response, and request errors are failed delivery, not success. |
| Discord webhook URL | POST; only when an eligible alert is emitted and configured | JSON body `{ "content": message }`; accepts HTTP 200/204. | Missing URL or request/non-success response means not delivered. |

CoinGecko client retries are bounded and apply to idempotent GETs; this audit did not establish a single global limiter shared by all sources. The **500,000 calls/month and 500 RPM** values are project plan assumptions in documentation, not measured entitlement evidence. Normal production collection is about 33 CoinGecko requests/run; with a 10-minute target that is approximately 142,560 requests per 30-day month before retries/history jobs. Source-specific account quotas should be confirmed before release.

### Supabase schema and sampled row counts

The live database had the eight tables below. Counts are read-only and sampled at **2026-12-08 15:19:52 UTC**; they will change as the collector runs.

| Table | Principal columns (actual migration) | Rows |
|---|---|---:|
| `stablecoins` | `id`, `symbol`, `name`, `mint_address`, `decimals`, `coingecko_id`, `pyth_feed_id`, `mint_authority_active`, `freeze_authority_active`, `is_active`, `created_at` | 7 |
| `pools` | `id`, `stablecoin_id`, `pool_address`, `dex_name`, `base_symbol`, `quote_symbol`, `is_canary_pool`, `created_at` | 22 |
| `collector_runs` | `id`, `started_at`, `completed_at`, `status`, `assets_processed`, `error_summary` | 39 |
| `asset_snapshots` | `id`, `run_id`, `stablecoin_id`, `captured_at`, DEX/oracle price and age/confidence/spread, liquidity/change, pool dominance/z-score, holder share/delta, `signal_scores_json`, score, status | 266 |
| `pool_snapshots` | `id`, `run_id`, `pool_id`, `captured_at`, base/quote reserves, dominance, liquidity, volume, price, source | 833 |
| `holder_snapshots` | `id`, `run_id`, `stablecoin_id`, `captured_at`, `top10_share_pct`, `top_holders_json` | 266 |
| `alerts` | `id`, `stablecoin_id`, `triggered_at`, severity/status transition, score, reason, consecutive breaches, Telegram/Discord delivery booleans, cooldown timestamp | 14 |
| `raw_api_logs` | `id`, `run_id`, source, endpoint, HTTP status, fetch time, sanitized payload JSON | 2,698 |

The migrations add indexes for asset/pool/run/time lookups. The `pools` uniqueness rule is per `(stablecoin_id, pool_address)`, so the 22 rows represent 22 asset-pool associations over 18 physical pool addresses. `pool_vaults.json` is not a database table.

### Seven tracked mints and current verification

The following token program, decimals, and active-authority flags were checked by read-only `getMultipleAccounts` against Solana mainnet and agree with the registry. Program ids are `TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA` (legacy SPL Token) and `TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb` (Token-2022). “Active” means the mint account currently contains that authority option; it is not a score signal.

| Symbol | Mint address | Program | Decimals | Mint authority | Freeze authority | Pyth registry / live sample |
|---|---|---|---:|---|---|---|
| USDC | `EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v` | SPL Token | 6 | Active | Active | Feed id registered; heartbeat null and live price unavailable in sampled runs |
| USDT | `Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB` | SPL Token | 6 | Active | Active | Feed id registered; heartbeat null and live price unavailable |
| PYUSD | `2b1kV6DkPAnxd5ixfnxCpjxmKwqjjaYmCZfHsFu24GXo` | Token-2022 | 6 | Active | Active | Feed id registered; heartbeat null and live price unavailable |
| USDS | `USDSwr9ApdHk5bvJKMjzff41FfuX8bSxdKcR81vTwcA` | SPL Token | 6 | Active | Active | Feed id registered; heartbeat null and live price unavailable |
| USDG | `2u1tszSeqZ3qBWF3uNGPFc8TzMk2tdiwknnRMWGWjGWH` | Token-2022 | 6 | Active | Active | Feed id registered; heartbeat null and live price unavailable |
| USDe | `DEkqHyPN7GMRJ5cArtQFAWefqbZb33Hyf6s5iCwjEonT` | SPL Token | 9 | Active | Inactive | No feed registered |
| USD1 | `USD1ttGY1N17NEEHLmELoaybftRBUSErhqYiQzvEmuB` | SPL Token | 6 | Active | Active | Feed id registered; heartbeat null and live price unavailable |

All seven are `is_active=true` and `mint_verified=true` in the registry. Six assets have a feed id, but **all seven `pyth_heartbeat_sec` values are null**. The live sample has 38 Pyth missing-key log entries and null oracle prices in the newest asset snapshots. “Feed registered” must not be presented as “live oracle verified.”

### Twenty-two tracked pool associations

Liquidity figures below are the static `registry.json` probe values generated **2026-12-07 15:57:22 UTC**, not current pool balances. Stable-pair qualification is based on both registered mints matching the seven tracked stablecoin mints. The three MONERO/STELLAR associations are volatile pairs and are ineligible for skew scoring. Vault status is from `pool_vaults.json`: resolved means both vault mappings are present; unresolved means vault/mint/decimal entries are null.

| Asset association | Pair / DEX | Pool address | Probe liquidity | Classification / canary | Vaults |
|---|---|---|---:|---|---|
| USDC | MONERO/USDC · Raydium CLMM | `6nZfZE76wXYCSnRwmpQs1Dvz9QqyYNEzffDRUccHKvQy` | $5,880,967,638 | Volatile, excluded; flag=true (not <$100k) | Resolved |
| USDC | STELLAR/USDC · Raydium CLMM | `87nZScxSU4ZDrWBpztvv3UaUnJzNxigHzAmFgBUXm5qh` | $1,189,012,269 | Volatile, excluded; flag=false | Resolved |
| USDC | USDT/USDC · Byreal | `23XoPQqGw9WMsLoqTu8HMzJLD6RnXsufbKyWPLJywsCT` | $1,088,101 | Stable pair; flag=true | Resolved |
| USDC | MONERO/USDC · Raydium CLMM | `27d39pGpojuUEVaV25YNdr2uJQymWyBDy1JSy9gs6a2L` | $799,054,382 | Volatile, excluded; flag=false | Resolved |
| USDT | USDT/USDC · Byreal | `23XoPQqGw9WMsLoqTu8HMzJLD6RnXsufbKyWPLJywsCT` | $1,088,101 | Stable pair; flag=true | Resolved |
| USDT | USDC/USDT · Raydium CLMM | `BZtgQEyS6eXUXicYPHecYQ7PybqodXQMvkjUbP4R8mUU` | $1,739,551 | Stable pair; flag=false | Unresolved |
| USDT | USDT/USDC · Jupiter Lend AMM | `FfEJYz4hLLFe4KyNyKYCjvfhMfbtpLH3CXpcPe8nhmfy` | $3,065,055 | Stable pair; flag=false | Unresolved |
| PYUSD | PYUSD/USDC · Orca | `9tXiuRRw7kbejLhZXtxDxYs2REe43uH2e7k1kocgdM9B` | $16,845,827 | Stable pair; flag=true | Unresolved |
| PYUSD | USDe/PYUSD · Orca | `FXPopoKVLHeXonysHMEonZZJ4nsUdFqr4RpFuAvLUvFB` | $2,167,665 | Stable pair; flag=false | Resolved |
| PYUSD | PYUSD/USDT · Raydium CLMM | `E1m2emUUjz3AQEVKfwzohFqyxyJeXDG2ybimsuhNQnmx` | $28,579 | Stable pair; <$100k | Resolved |
| USDS | USDS/USDC · Raydium CLMM | `AS5MV3ear4NZPMWXbCsEz3AdbCaXEnq4ChdaWsvLgkcM` | $680,990 | Stable pair; flag=true | Unresolved |
| USDS | USDS/USDC · Orca | `AxqAWNZqozhTn2pkDPgpf5kc5DeBuhLKKNWnt3dLrxdi` | $26,834 | Stable pair; <$100k | Resolved |
| USDS | USDS/USDC · Saros DLMM | `DHXKB9fSff4LjubMFieKxaBrvNY6AzXVwaRLk5N2vs87` | $16,896 | Stable pair; <$100k | Resolved |
| USDG | USDG/USDC · Orca | `9RqDTfwCx2SgxsvKpspQHc38HUo3B6hRd3oR9JR966Ps` | $18,621,012 | Stable pair; flag=true | Unresolved |
| USDG | USDG/USDe · Orca | `5p58XYzEUuvceAb4momaQ943rTPLgigdBXtJNdnZTDJ9` | $1,363,697 | Stable pair; flag=false | Resolved |
| USDG | USDe/USDG · Meteora | `2QE3DepmF4kye9Y9Yh6AXEYUarRsoUFGzdoJhAa9BBQ6` | $1,531,436 | Stable pair; flag=false | Resolved |
| USDe | USDe/PYUSD · Orca | `FXPopoKVLHeXonysHMEonZZJ4nsUdFqr4RpFuAvLUvFB` | $2,167,665 | Stable pair; flag=true | Resolved |
| USDe | USDG/USDe · Orca | `5p58XYzEUuvceAb4momaQ943rTPLgigdBXtJNdnZTDJ9` | $1,363,697 | Stable pair; flag=false | Resolved |
| USDe | USDe/USDG · Meteora | `2QE3DepmF4kye9Y9Yh6AXEYUarRsoUFGzdoJhAa9BBQ6` | $1,531,436 | Stable pair; flag=false | Resolved |
| USD1 | USD1/USDC · Raydium CLMM | `BCDdHonby65iduz3Ev3c9v5XjNkzyu5e56KRFHpBM4T9` | $9,919,429 | Stable pair; flag=true | Unresolved |
| USD1 | USD1/USDC · Byreal | `HrWp3QR3hNeVy6tEZtcpsjwEiGgKJuL1NDP84EaaU2Nh` | $203,693 | Stable pair; flag=false | Resolved |
| USD1 | USD1/USDT · Meteora | `HepjpdsDHzcKEKazUruDkMLmPYVsBhr1ZLTQCaa9EAH9` | $2,610 | Stable pair; <$100k | Resolved |

Totals: **22 associations / 18 unique pools; 12 unique pools have resolved vault mappings, covering 16 associations; six associations are unresolved; 19 stable-stable associations and three volatile-pair associations; four associations are below $100k.** `is_canary_pool` is an independent registry flag: eight associations are flagged, including pools far above $100k. The pool table now displays this registry designation separately from the `<$100k` scoring-minimum label.

### Public demo presets checked

The UI labels these as public exchange hot-wallet examples. A read-only mainnet scan confirmed at least two tracked mints were present at probe time: Kraken-labelled preset had **six** tracked mints; Binance-labelled preset had **three**. No balances were copied into this report. These holdings can change, and the labels are the application's labels rather than an independent proof of account ownership.

| UI label | Public address | Tracked mints observed |
|---|---|---:|
| Kraken public hot wallet | `6LY1JzAFVZsP2a2xKrtU6znQMQ5h4i7tocWdgrkZzkzF` | 6 |
| Binance public hot wallet | `8DfHuYFv7VQ6wgcGtVDN2vtFn5ezF52hHNtPWYcqm8hU` | 3 |

## 4. Implemented formulas and calculation behavior

### Signal definitions and sub-scores

`collector/src/scoring.py` v1.1 uses weights **35/25/15/15/10** for Price Deviation, Pool Skew, Liquidity Drop, Oracle Health, and Holder Concentration. All sub-scores are bounded 0–100; higher is healthier. `_linear(x, anchors)` clamps below/above the first/last anchor and linearly interpolates between adjacent anchors.

| Signal | Current calculation and score anchors | Signal tier thresholds |
|---|---|---|
| Price Deviation | Collector `DEX_USD = Σ(pool_price×pool_liquidity)/Σ(pool_liquidity)` over positive-liquidity pools whose two provider mints are verified stablecoin mints and include the tracked asset. Volatile pairs are excluded from asset-level price and tracked-liquidity aggregation. Score input `d = abs(DEX_USD − 1.00) × 100` (%). Score anchors: `(0,100), (0.10,90), (0.30,75), (0.75,50), (1.50,0)`. | Watch `d ≥ 0.30%`; Warning `≥0.75%`; Critical `≥1.50%`. |
| Pool Skew | Helius raw token amount is converted by decimals in RPC parsing; each reserve USD value is `token_amount×token_price_usd`. For a verified stable pair, `dominance_pct=100×max(reserveA_USD,reserveB_USD)/(reserveA_USD+reserveB_USD)` (null for unverified/nonpositive/missing pair evidence). Scoring pools must have valid 0–100 dominance and liquidity **≥$100,000**. `D` is the provided liquidity-weighted stable-pair dominance; otherwise code derives `Σ(dominance×liquidity)/Σ(liquidity)`. History query is bounded to up to 48 prior observations per pool; scoring requires ≥24 valid timestamps spanning ≥24h. Sample standard deviation (`n−1`) yields `z=(current−mean)/sd`; it selects the maximum available pool z-score. Score `D` anchors: `(0,100),(60,100),(75,60),(85,0),(100,0)`. Z anchors: `(-100,100),(1,100),(2,75),(3,50),(4,0)`. With baseline final score is `min(D-score,z-score)`; without it D-score only, bootstrap mode. | Watch `z≥2`; Warning `D≥75` or `z≥3`; Critical `D≥85` or `z≥4`. |
| Liquidity Drop | `change_24h_pct=100×(current_total_liquidity−prior_total_liquidity)/prior_total_liquidity`; prior asset snapshot is selected in the 23–25 hour lookback band. Score anchors: `(-100,0),(-50,0),(-35,50),(-20,75),(0,100),(100,100)`. | Watch `change≤−20%`; Warning `≤−35%`; Critical `≤−50%`. |
| Oracle Health | Collector spread is `100×abs(DEX_price−oracle_price)/abs(oracle_price)`. `age_ratio=oracle_age/heartbeat`. Maximum acceptable age is `min(60s, 2×heartbeat)` when heartbeat is positive, otherwise 60s. Spread score anchors: `(0,100),(.10,100),(.25,75),(.50,50),(1,0)`. Age score anchors: `(0,100),(1,100),(2,75),(4,0)`. If both dimensions exist, use the lower score; if one exists, use that dimension. | Watch age ratio `≥2` or spread `≥.25%`; Warning spread `≥.50%`; Critical spread `≥1.00%`. |
| Holder Concentration | Holder API top-holder percentages are summed for top-10 share; `delta_pts=current_top10_share−prior_top10_share` in percentage points, requiring comparable prior share. Score anchors: `(-100,100),(0,100),(5,75),(10,0)`. | Watch delta `>0`; Warning `≥5 pts`; Critical `≥10 pts`. |

The Price and Pool Skew signals are the core score requirements. For available signal set `A`, let `Wᵢ` be each base weight and `Sᵢ` its score:

`PegHealth = round( Σ(i∈A)(Wᵢ×Sᵢ) / Σ(i∈A)Wᵢ, 1 )`

Each effective weight is `100×Wᵢ/Σ(A)W`; unavailable signals get effective weight 0. If either core signal is unavailable or stale, or no valid total is possible, result is exactly `peg_health_score=null`, `status="Unknown"`. Optional missing signals are excluded and remaining weights renormalized. Missing evidence is not scored as zero.

### Overall status, overrides, and alert anti-noise

Raw score tiers are `Normal ≥90`, `Watch ≥75`, `Warning ≥50`, `Critical <50`. More adverse per-signal tiers can elevate aggregate status, with a special cap for non-price/non-oracle Critical signals: those signal tiers contribute at most Warning as an aggregate severity. Price deviation ≥1.50% or a confirmed fresh DEX/Pyth spread ≥1.00% can unilaterally force Critical.

Pool-only escalation is capped when price deviation is below 0.25% and no other available signal is elevated: bootstrap or z<3 is capped at Watch; a calibrated z≥3 is capped at Warning. A separate guard downgrades pool-only Critical to Warning when the weighted score of available non-pool signals is null or ≥50. Pool-only skew is therefore not a unilateral Critical override.

Alert eligibility is narrower than status calculation: the implementation counts consecutive **Warning/Critical** snapshots, requires two, and any other status (including Unknown) breaks the run. `should_emit_alert` does not alert on Watch even though schema/docs allow Watch severity. On eligible runs it reads the latest alert for the asset, uses a 60-minute cooldown, and bypasses cooldown only for **Warning → Critical** escalation. Same-severity failures can retry an undelivered configured channel within 60 minutes. Alert messages include active Warning/Critical signal names, observed time, score/price, and attribution.

Hysteresis applies when candidate status improves from a prior elevated status: every saved cause must clear its recovery margin for **two consecutive** readings. Implemented recovery margins:

| Cause / prior tier | Recovery condition |
|---|---|
| Price | Watch deviation `<0.24%`; Warning `<0.60%`; Critical `<1.20%`. |
| Pool skew | Critical: dominance `<80%` and z `<3.5`; Warning: `<70%` and z `<2.5`; Watch: `<70%` and z `<1.5`. If a prior z-score existed and current z is missing, it does not clear. |
| Liquidity | Watch change `>−15%`; Warning `>−30%`; Critical `>−45%`. |
| Oracle | Critical spread `<0.90%`; Warning `<0.40%`. For Watch, prior spread ≥0.25% must fall `<0.15%`, and/or prior age ratio ≥2 must fall `<1.5`; all applicable checks must pass. |
| Holder concentration | Watch delta `<−1 pt`; Warning `<4 pts`; Critical `<9 pts`. |

The alert cooldown implementation is **per latest alert row**, not independent per asset/severity as the methodology UI says. It selects only one prior alert and compares the current severity against that row. This is a material docs/code distinction.

### Freshness, depth estimates, wallet math, and replay runner

- Web freshness: `age≤1,200s` Fresh; `1,200s<age≤3,600s` Delayed; `age>3,600s`, missing/invalid timestamp, or timestamp >60 seconds in the future Stale. Delayed preserves score/status and exact age; Stale forces Unknown and null score on overview and asset detail. A future timestamp within the 60-second clock-skew tolerance has age zero.
- Asset depth: for each 1%, 3%, 5% impact label, `estimate=(liquidity_usd/2)×(sqrt(1+impact_pct/100)−1)`. It is a TVL-derived constant-product approximation, not CLMM tick math, route simulation, or an executable quote. Missing liquidity yields null.
- Wallet holdings: queries both SPL programs, matches returned mint against active registry, validates program owner/mint owner/decimals and positive balance. `balance=uiAmountString`, falling back to `raw_amount/10^decimals`; price is last DEX observation if fresh/usable, otherwise explicitly marked `$1.00` reference. `value=balance×mark_price`; `portfolio_share=100×value/total_value`; each loss is `value×scenario_fraction`. Portfolio scenario losses are sums of per-holding losses. `watch_warning_critical_exposure_usd` sums Watch+Warning+Critical; Unknown exposure is separately returned and labelled `Unscored (Unknown) Exposure`.
- Replay selection requires ≥960 hourly candles spanning ≥40 days. It selects high-deviation or high intrabar-range candles, ranks by deviation/range, avoids same-asset/same-pool peaks within 24h, and uses a ±12h window. Historical OHLCV is stepped in timestamp order through real `score_snapshot` and `should_emit_alert`; it uses close for score and keeps pool observations, oracle, liquidity-change, and holder signals null/unavailable. Since Price and Pool Skew are core and pool observations are empty, historical price-only episodes correctly produce Unknown/null scores rather than invented scores. The replay helper evaluates eligibility in-memory; it does not persist alerts or dispatch Telegram/Discord.

The checked-in replay dataset was generated at `2026-12-08T07:37:52.362584Z` and contains:

| Replay episode | Source/window UTC | Peak deviation | Lowest score / alert outcomes |
|---|---|---:|---|
| USDe historical 1 | CoinGecko hourly OHLCV, Orca `FXPopoKVLHeXonysHMEonZZJ4nsUdFqr4RpFuAvLUvFB`; Nov 13 14:00–Nov 14 14:00, peak Nov 14 02:00, 2026 | 8.1838% | No numeric score; Unknown; 0 alerts |
| USDe historical 2 | Same pool/source; Nov 23 11:00–Nov 24 10:00, peak Nov 23 22:00, 2026 | 7.5329% | No numeric score; Unknown; 0 alerts |
| USDe historical 3 | Same pool/source; Dec 4 10:00–Dec 5 10:00, peak Dec 4 22:00, 2026 | 8.0519% | No numeric score; Unknown; 0 alerts |
| USDe live capture | Supabase collector snapshots; Dec 7 16:14:44–Dec 8 07:31:36, 2026 | 0.7157% | Lowest score 39.5; first Watch at window start, first Warning Dec 8 04:05:04, no Critical; 2 replayed alerts (not externally delivered) |

## 5. Frontend routes, components, and design system

### Route and component inventory

| Route | Implemented sections and controls |
|---|---|
| `/` Overview | Data-as-of header; KPI strip (tracked assets, status counts, last collector run/cadence, 24h alerts); severity-sorted seven-asset heat grid with status/freshness, score/available/breached signals, DEX price/bps, stable-pair dominance, tracked liquidity/24h trend, holder share, signal reason, one-line protocol guardrail summary, and asset link; latest ten persisted alerts with explicit empty state; CoinGecko/source attribution. |
| `/assets/[symbol]` | Breadcrumb; status/score and signal-availability header; four measurements (DEX price/deviation, dominance, liquidity/24h change, observation time/freshness); verified mint with copy and Solscan controls; mint/freeze authority badges; five signal cards with raw metrics, score, normalized weight, unavailable/bootstrap states; dedicated **Protocol & Issuer Risk Guardrails (Economic Logic Checks)** card with vector state, evidence, and separate lending/issuer actions; price and score Recharts with collapsible tabular alternatives; associated pool table with separate designated-canary and below-minimum labels; Pyth/oracle and holder-support cards; attribution. Pool table headers: **Pool / DEX, Pair, Liquidity, Stable-pair dominance, Est. depth @ 1%, Est. depth @ 3%, Est. depth @ 5%**. |
| `/collateral-stress` (`/wallet-exposure` redirects) | Paste-only protocol reserve/vault address input, Scan submit, busy/error/status states, two labelled public reserve/custody examples; KPI strip for total tracked value, `Watch / Warning / Critical Exposure`, separately labelled `Unscored (Unknown) Exposure`, and −10% loss; valid-empty state; holdings/scenario table and portfolio total; grouped horizontal Recharts scenario-loss chart; privacy and CoinGecko/Helius attribution. Table columns: **Stablecoin, Balance, Value, Portfolio, −1%, −3%, −5%, −10%**; status, score, and freshness appear inside the Stablecoin cell. |
| `/replays` | Episode selector buttons with asset/window/deviation/lowest score/alert count/scope; **Mechanism & Exploit-Logic Lesson** callout with evidence limits; audit-metric strip; historical price chart with peg/watch/warning/critical bands and alert markers plus a collapsible OHLCV table; score chart or honest no-score state with a collapsible score/status table; alert firing log with empty state; active/unavailable signal and caveat callout. Log columns: **Timestamp · UTC, Transition, Score, Triggering reason**. |
| `/methodology` | Score introduction/formula; 3-tier freshness table; weights; signal thresholds table; Economic Exploit-Logic & Protocol Guardrails classifier contract; Solana CLMM calibration cards; persistence/cooldown/hysteresis notes; last 20 collector runs table; provider/source list and limitations; attribution. Run columns: **Started (UTC), Completed (UTC), Outcome, Assets processed, Notes**. |
| `/brief` | Server-rendered weekly Protocol Risk Markdown brief with per-asset guardrail review, copy-Markdown control, live database content and attribution. |
| Shared layout | Geist Sans/Mono, brand header, desktop navigation links to Overview/Collateral Stress/Event Replays/Methodology/Weekly Brief, `LastUpdated`, mobile horizontal link strip, and footer attribution/read-only note. |

The mobile strip is wrapped in a labelled `<nav>` landmark; desktop and mobile links expose route-aware selected state and `aria-current`. Navigation and example buttons meet the 44px minimum touch-target height. Tables scroll horizontally, and price/score charts include collapsible tabular alternatives.

### API routes and response/cache contracts

| API | Method / inputs | Response shape and errors | Cache behavior |
|---|---|---|---|
| `/api/overview` | GET; none | `generated_at`, `data_as_of`, `freshness_policy`, assets with projected metric/signal/status/freshness fields, collector summary, recent alerts, attribution; 503 safe error on database failure. | Dynamic handler; shared 30s s-maxage + 60s stale-while-revalidate. |
| `/api/assets/[symbol]` | GET; symbol path segment | Asset identity, latest snapshot, freshness, history, latest pool rows/depth estimates, holder observation, alerts, attribution; 404 unknown symbol; 503 safe error. | Same shared cache helper. |
| `/api/collateral-stress` | POST JSON `{ "address": "..." }`; rate-limited per client IP; legacy `/api/wallet-exposure` remains available | 400 invalid JSON/address; 429 rate limit; 502 RPC/data failure; success `{ holdings, summary, scanned_at, attribution, privacy_note }`. The submitted address is not included in the success DTO. | `no-store, private, max-age=0` plus `Pragma: no-cache`. |
| `/api/replays` | GET; none | Bundled replay document `{ generated_at, methodology_version, replays, attribution }`; source includes time-series points, alerts, metrics and caveats; catch path returns safe HTTP 500 JSON with attribution. | Handler marked dynamic; JSON is static import, not rebuilt. |
| `/api/methodology` | GET; none | Version, score range, weights, thresholds, freshness/alert rules, limitations, sources, recent uptime history, attribution; 503 on data failure. | Shared cache helper. |
| `/api/brief` | GET; none | Generated Markdown report and metadata/attribution from live server-side Supabase query; 503 safe error. | Dynamic, no-store/private; no deploy needed for new database observations. |

Shared `apiError` includes attribution and inherits the public cache header; this also caches error responses briefly. Wallet and brief are intentionally no-store exceptions.

### Visual tokens and chart styling

`web/src/app/globals.css` defines the dark “Reserve Desk” system in OKLCH; `DESIGN.md` documents the same values. Approximate sRGB/hex and HSL conversions below are rounded display conversions from the source OKLCH values (not alternate source tokens).

| Role | Source token | OKLCH | Approx. sRGB hex; RGB; HSL |
|---|---|---|---|
| Main background | `--background` | `oklch(0.17 0.018 248)` | `#091017`; `9,16,23`; `209° 43% 6%` |
| Panel surface | `--surface` | `oklch(0.205 0.018 248)` | `#11181F`; `17,24,31`; `210° 30% 9%` |
| Raised surface | `--surface-raised` | `oklch(0.235 0.02 248)` | `#171F27`; `23,31,39`; `210° 27% 12%` |
| Recessed surface | `--surface-recessed` | `oklch(0.185 0.016 248)` | `#0D131A`; `13,19,26`; `210° 32% 8%` |
| Primary text | `--ink` | `oklch(0.94 0.008 236)` | `#E6ECF0`; `230,236,240`; `204° 24% 92%` |
| Supporting text | `--ink-secondary` | `oklch(0.78 0.018 236)` | `#ADB9C2`; `173,185,194`; `204° 14% 72%` |
| Muted text | `--ink-muted` | `oklch(0.68 0.018 236)` | `#8E9AA2`; `142,154,162`; `204° 10% 60%` |
| Strong / subtle dividers | `--line` / `--line-subtle` | `oklch(0.36 0.022 248)` / `oklch(0.29 0.018 248)` | `#343E48` (`52,62,72`) / `#242C34` (`36,44,52`) |
| Accent / deep accent | `--accent` / `--accent-deep` | `oklch(0.78 0.105 190)` / `oklch(0.65 0.11 190)` | `#59CDC6` (`89,205,198`) / `#10A49E` (`16,164,158`) |
| Normal | `--normal` | `oklch(0.76 0.13 154)` | `#67C98B`; `103,201,139`; `142° 48% 60%` |
| Watch | `--watch` | `oklch(0.81 0.13 85)` | `#E7BA54`; `231,186,84`; `42° 76% 62%` |
| Warning | `--warning` | `oklch(0.75 0.15 55)` | `#F59145`; `245,145,69`; `26° 90% 62%` |
| Critical | `--critical` | `oklch(0.68 0.19 25)` | `#F75D59`; `247,93,89`; `1° 91% 66%` |
| Unknown | `--unknown` | `oklch(0.72 0.025 245)` | `#98A7B4`; `152,167,180`; `208° 15% 65%` |

Status badge foregrounds use the semantic tokens above. Their backgrounds are `oklch(0.27 0.06 154 / 0.28)` Normal, `oklch(0.28 0.07 85 / 0.23)` Watch, `oklch(0.27 0.07 55 / 0.24)` Warning, `oklch(0.25 0.07 25 / 0.27)` Critical, and `oklch(0.27 0.018 245 / 0.4)` Unknown; these alpha colors composite over the surrounding panel.

Freshness badges use source colors `oklch(0.82 0.12 154)` Fresh foreground (`#82DBA0`, RGB `130,219,160`, HSL `140° 55% 68%`), `oklch(0.88 0.12 85)` Delayed foreground (`#FCD176`, RGB `252,209,118`, HSL `41° 95% 73%`), and `var(--unknown)` Stale foreground (`#98A7B4`, RGB `152,167,180`, HSL `208° 15% 65%`). Borders are respectively `oklch(0.49 0.08 154 / 0.65)`, `oklch(0.5 0.1 85 / 0.68)`, and `var(--line)`; backgrounds are `oklch(0.26 0.035 154 / 0.58)`, `oklch(0.27 0.045 85 / 0.58)`, and `var(--surface-recessed)`. Freshness labels are explicit and distinct from status. Alpha badge colors vary after compositing over the actual panel.

The type system uses `Geist` and `Geist_Mono` from `next/font/google`, bundled/self-hosted by Next at runtime and mapped to `--font-geist-sans` / `--font-geist-mono`; measurements use `tabular-nums` / `font-variant-numeric: tabular-nums lining-nums`. Tailwind CSS is imported and maps background/foreground/sans/mono tokens, while most detailed dashboard styling is custom CSS classes.

Charts use `--chart-line` / `--accent` for lines, `--line-subtle` for dashed grid, semantic `--watch`, `--warning`, `--critical` for threshold areas/lines and scenario bars, and custom dark tooltip styling. Replays use peg `$1`, Watch ±0.30%, Warning ±0.75%, Critical ±1.50%; asset history shows peg/Watch/Warning, with score guide lines at 90 and 75. CSS includes responsive breakpoints at 1120, 820, and 600px (some page-specific rules also use 1000/680px) and reduced-motion handling. Static implementation review is not a measured WCAG contrast certification; primary text is high contrast, while the smallest muted labels and semantic/alpha badges warrant automated contrast testing.


## 6. Security, privacy, and compliance controls

- **Secrets:** tracked-file scan found no tracked `.env` and no credential matching real-key patterns. `.env.example` contains empty placeholders; `.gitignore` excludes `.env`, `.env.*` with an example exception, Python virtualenv/cache artifacts, Node/Next/Vercel/coverage output, private-key extensions, OS files, and VS Code settings. `.mcp.json` and `.github/` are not ignored. No `NEXT_PUBLIC_` provider/database secrets were found. Test-only sanitizer cases contain synthetic API-key-shaped examples under `collector/tests/test_alerts.py`; these are fixtures, not credentials. No values are reproduced here.
- **Secret isolation:** CoinGecko, Supabase, Helius, Pyth, and notification credentials are read server-side by Python or Next.js handlers. Web DB code uses server-only module boundaries; no credential is intentionally passed to client code.
- **Raw logs:** CoinGecko endpoint sanitizer removes URL query strings and credentials before persistence; report output is not copied from raw payload logs. Security docs prohibit addresses in raw logs.
- **Wallet endpoint:** POST-only; custom Base58 alphabet/32-byte decoded-length validation; 15 requests/client/minute; two JSON-parsed RPC calls across legacy SPL and Token-2022; `no-store`; no address echoed to response, SQL, or explicit application logs. Public user-scanned addresses are not persisted in the schema. The two example addresses are public presets only.
- **Limits to these controls:** Rate limiting is an in-memory Node process map, so limits are not global across serverless instances and reset on cold starts/restarts. The handler trusts `x-real-ip` or the first `x-forwarded-for` value supplied by the hosting proxy. No explicit request-body byte cap or maximum number of returned token accounts is visible. These are release-hardening gaps, not evidence that submitted reserve addresses are stored.
- **Attribution and content:** exact `Data by CoinGecko API` appears in dashboard pages, APIs, alerts, replay payloads, and briefs. No submitted reserve address or account-derived identifier is included in telemetry or alert messages.
- **Production status:** the README still has a Vercel URL, demo-video URL, and screenshot placeholders. No deployed URL, Vercel configuration, or production secret setup was verified in this audit.

## 7. Code-versus-docs drift and review checklist

### Material discrepancies and risks

1. **[RESOLVED 2026-12-10] Volatile pools excluded from asset-level price/liquidity aggregation.** **Location:** `collector/src/collect.py::_compute_metrics`; `collector/tests/test_scoring.py`. Asset-level price and total liquidity now use only provider-identified pairs whose two mints are verified stablecoin mints and include the tracked asset. Pool-level provider observations are retained; skew evidence still additionally requires matching Helius vault mints/reserves. Regression assertions prove a volatile pool cannot affect price or tracked liquidity.
2. **[RESOLVED 2026-12-10] Pool-skew recovery key aligned.** **Location:** `collector/src/scoring.py::_recovery_cleared`; `collector/tests/test_scoring.py`. Recovery reads `liquidity_weighted_stable_pair_dominance_pct` and falls back to `worst_pool_dominance_pct` for legacy snapshots. A two-reading recovery regression covers the weighted key.
3. **[RESOLVED 2026-12-10] Future/missing snapshot timestamps rejected consistently.** **Location:** `collector/src/scoring.py::score_snapshot`; `web/src/lib/freshness.ts`; `web/src/lib/brief.ts`. Missing or non-datetime collector timestamps and timestamps more than 60 seconds in the future are stale; the dashboard and brief use the same 60-second tolerance and keep stale score/status as Unknown/null. Collector tests cover the invalid cases.
4. **[RESOLVED 2026-12-10] Alert policy aligned with methodology copy.** **Location:** `collector/src/alerts.py`; `web/src/lib/data.ts`; `/methodology`; weekly brief generators; `docs/SCORING_METHODOLOGY.md`. Watch is displayed but not pushed; Warning/Critical require two consecutive readings; the 60-minute cooldown is evaluated against the asset's latest alert, with Warning→Critical escalation bypass and undelivered-channel retry preserved.
5. **[OPEN] Current Pyth source is unavailable in live evidence.** **Location:** `collector/src/pyth_client.py`, `.github/workflows/collect.yml`, live `raw_api_logs`/snapshots. A 2026-12-10 live collector run processed all seven assets with partial status; `PYTH_API_KEY` was not configured, Pyth observations were unavailable, and 12 pool vault mappings resolved while some tracked pairs remained unresolved. **Impact:** five-signal live coverage is not currently realized. **Action:** configure the key in the deployment secret store or explicitly present Oracle Health as unavailable.
6. **[P1] Replay dataset is not a live replay service and historical windows are price-only.** **Location:** `collector/src/build_replays.py`, `web/src/data/replays.json`, `web/src/app/api/replays/route.ts`. `/api/replays` imports bundled JSON; route is dynamic but does not refresh it. Dataset generation time was `2026-12-08T07:37:52Z`, roughly 7h42m before the sampled DB query. Historical OHLCV cases have no pool/oracle/holder evidence, so all have Unknown/null scores and zero alert firings despite large historical price excursions. The one live collector capture has a lowest score of 39.5 and two replayed alerts, which were not externally delivered. **Impact:** the implemented replay is not a historical multi-signal scoring demonstration. **Action:** keep current caveat prominent; avoid claims beyond the available data, or generate only when real historical core evidence exists.
7. **[RESOLVED 2026-12-10] Replay error response uses HTTP 500.** **Location:** `web/src/app/api/replays/route.ts`. The catch path returns a safe error payload with attribution and explicit status 500.
8. **[RESOLVED 2026-12-10] Canary designation separated from scoring minimum.** **Location:** `web/src/lib/data.ts`; asset pool table. `is_canary_pool` now remains the registry designation and a separate `below_scoring_minimum` value indicates liquidity under $100k; the UI labels them separately.
9. **[RESOLVED 2026-12-10] Collateral Stress KPI labels its scope and Unknown value.** **Location:** `web/src/app/api/collateral-stress/route.ts`; `web/src/app/api/wallet-exposure/route.ts`; `web/src/components/WalletExposureScanner.tsx`. The compatibility API returns Watch/Warning/Critical exposure under an explicit field name; the UI labels it `Watch / Warning / Critical Exposure` and displays `Unscored (Unknown) Exposure` separately.
10. **[RESOLVED 2026-12-10] Invalid collector timestamps fail closed.** **Location:** `collector/src/scoring.py::score_snapshot`; `collector/tests/test_scoring.py`. Missing, non-datetime, and >60-second-future timestamps force stale/Unknown/null rather than substituting the current time.
11. **[CLARIFIED 2026-12-10] Header check and snapshot capture timestamps are distinct.** **Location:** `web/src/components/LastUpdated.tsx`. It now labels `Checked` and `Snapshot` separately; the header check does not itself refresh server-rendered measurements, which still update on navigation/reload.
12. **[PARTIALLY DOCUMENTED] Scheduled workflow trigger/cadence.** **Location:** `.github/workflows/collect.yml`; `docs/ARCHITECTURE.md`; `README.md`. The workflow contains `workflow_dispatch` and a `*/10` GitHub schedule fallback; docs now describe the intended separate 15-minute cron-job.org dispatch and the Python 3.12 Ubuntu runner. The external scheduler configuration is not versioned here, so its deployment and measured effective cadence still require operator confirmation.
13. **[RESOLVED 2026-12-10] CoinGecko runtime use distinguished from registry/discovery.** **Location:** `README.md` CoinGecko section. The README identifies the static registry, scheduled token-price/token-info/top-holder/pool-detail calls, top-pools discovery as not scheduled, manual replay OHLCV builds, and conditional Pyth configuration.
14. **[RESOLVED 2026-12-10] Navigation and chart accessibility hardening.** **Location:** `web/src/components/SiteNavigation.tsx`; `web/src/app/layout.tsx`; `web/src/app/globals.css`; chart components. Desktop/mobile navigation are labelled landmarks with route-aware `aria-current`; nav links and example wallet buttons meet 44px minimum height; chart series have collapsible tabular alternatives.

### Tunable and release-review checklist

| Knob / decision | Current value / evidence | Source location |
|---|---|---|
| Base signal weights | Price 35, skew 25, liquidity 15, oracle 15, holders 10 | `collector/src/scoring.py:12-18`; `web/src/lib/data.ts:399-407`; methodology page |
| Freshness used by scorer | 20 minutes | `collector/src/scoring.py:10`, `:264-272` |
| Dashboard freshness | ≤20m Fresh, >20m–≤60m Delayed, >60m/missing/invalid/>60s future Stale; 60s future clock-skew tolerance | `web/src/lib/freshness.ts`; page projection `web/src/lib/data.ts` |
| Score status cutoffs | 90 / 75 / 50 | `collector/src/scoring.py:457-480` |
| Price signal anchors/tiers | 0.1/0.3/0.75/1.5% anchors; tier flags .30/.75/1.50 | `collector/src/scoring.py:280-306` |
| Stable-pool skew minimum and baseline | $100k; ≥24 observations spanning ≥24h; D anchors 60/75/85; z anchors 1/2/3/4 | `collector/src/scoring.py:10-11, 72-211`; history selection in `collector/src/collect.py` |
| Liquidity-drop thresholds | −20/−35/−50%; 24-hour input | `collector/src/scoring.py:316-345` |
| Oracle scoring thresholds | 60s/2× heartbeat; spread .25/.50/1.00%; age ratio 2/4 anchors | `collector/src/scoring.py:357-414` |
| Holder concentration thresholds | positive / +5 / +10 percentage points | `collector/src/scoring.py:420-451` |
| Solo-skew caps | Watch in bootstrap or z<3; Warning when calibrated z≥3; no solo Critical | `collector/src/scoring.py:490-545` |
| Recovery margins | Tier-specific values listed in Section 4; 2 consecutive recoveries | `collector/src/scoring.py:599-752` |
| Alert persistence / cooldown | 2 Warning/Critical readings; Watch not pushed; 60 minutes against latest asset alert; Warning→Critical bypass | `collector/src/alerts.py`; `web/src/lib/data.ts`; methodology docs |
| Depth impact scenarios/formula | 1%, 3%, 5%; TVL constant-product approximation | `web/src/lib/data.ts:354-376` |
| Collateral Stress haircut scenarios | 1%, 3%, 5%, 10%; reserve balance × marked value × scenario; 15/min | `web/src/app/api/collateral-stress/route.ts` (legacy implementation: `web/src/app/api/wallet-exposure/route.ts`) |
| Reserve status exposure | Watch+Warning+Critical; Unknown shown separately as unscored exposure | `web/src/app/api/collateral-stress/route.ts`; `web/src/components/WalletExposureScanner.tsx` |
| Public reserve/custody presets | Named public Solana reserve/custody examples | `web/src/components/WalletExposureScanner.tsx` |
| Replay episode selection | 40 days, 960 hourly candles, ±12h, max 3 historical plus live capture | `collector/src/build_replays.py:28-34, 152-240, 248-320, 679-755` |
| HTTP cache | `public, s-maxage=30, stale-while-revalidate=60` | `web/src/lib/api-response.ts:1-17`; brief/wallet exceptions in their routes |
| Status/chart colors | OKLCH CSS variables in Section 5 | `web/src/app/globals.css:1-31`; chart references in `web/src/components/PriceCharts.tsx`, `ReplaysExplorer.tsx`, `WalletExposureScanner.tsx` |
| Collector schedule/runtime | cron-job.org 15m dispatch intended; `*/10` Actions fallback; Ubuntu, Python 3.12, 8m timeout; external scheduler config not tracked | `.github/workflows/collect.yml`; `docs/ARCHITECTURE.md`; `README.md` |
| Phase 6 deliverables | `/brief` and README exist; Vercel/video/screenshots remain placeholders/unverified | `web/src/app/brief/`, `collector/src/weekly_brief.py`, `README.md:1-20, 120-175` |

## 8. Prioritized findings, positive controls, and next steps

### Highest-priority actions

1. **Completed 2026-12-10:** restrict asset-level price/liquidity aggregation to verified stable-to-stable pools, with regression coverage.
2. **Completed 2026-12-10:** align pool-skew recovery keys and test two-reading recovery.
3. **Completed 2026-12-10:** reject missing/invalid/future timestamps consistently in collector, dashboard, and brief paths.
4. **Completed 2026-12-10:** align published alert behavior, Watch handling, latest-alert cooldown, and Warning→Critical bypass.
5. **Make replay semantics unmistakable:** current historical price-only windows cannot yield score/status/alerts because pool skew is core. Keep Unknown/null; do not describe these as full multi-signal stress replays until real historical pool evidence is available.
6. **Resolve Pyth key/configuration** before claiming live oracle coverage; otherwise explicitly report it as unavailable in the deployed experience.
7. **Completed 2026-12-10:** distinguish registry canary designation from the <$100k scoring minimum and label wallet Unknown exposure separately.
8. **Completed 2026-12-10:** add semantic active navigation, 44px targets, and tabular chart alternatives.
9. **Open before submission:** replace the README's app/video/screenshot placeholders, verify an actual Vercel deployment, confirm the external scheduler configuration, and observe effective cadence.

### Positive findings to preserve

- Nulls, stale status, and unavailable signals are generally represented explicitly; stale asset snapshots force Unknown/null.
- Token-2022 and legacy SPL are both handled for wallet scans; on-chain mint decimals/program ownership were independently checked.
- No submitted reserve address is persisted in the database, and Collateral Stress API responses are no-store.
- Database access uses parameterized SQL and separate pooler connection modes; credentials are not exposed through `NEXT_PUBLIC_*`.
- Replays preserve missing signals as null and the UI explicitly says no missing historical signals were fabricated.
- Attribution is visible in the shared footer and appears in data-bearing API/alert/brief paths.
- The visual system uses semantic OKLCH tokens, visible focus, reduced-motion handling, scrollable tables, explicit error/empty states, and a restrained product-appropriate palette.

### Frontend follow-up

- **Completed 2026-12-10:** route-aware semantic navigation, 44px controls, chart data tables, and explicit replay error status.
- **Remaining:** visual breakpoint/contrast review and production browser/assistive-technology evidence.

Re-run `/impeccable audit` after any further UI changes to compare the accessibility, performance, theming, responsive, and anti-pattern scores.

### Audit completion note

The original report was a read-only audit. The 2026-12-10 hardening follow-up modified collector/web source and tests, documentation, and live Supabase telemetry. `python -m pytest -v collector/tests` passed (83 tests); web lint, type-check, and production build passed. A live collection processed all seven assets with `partial` status because Pyth was unconfigured and some vault pairs remained unresolved. No `.env` content or credential values were printed; production Vercel, external scheduler, and assistive-technology checks remain outstanding.
