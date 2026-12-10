# Solana Stablecoin Peg-Health Monitor

**A read-only Solana risk monitor for stablecoin issuers, lending/borrowing protocols, vault curators, and depeg analysts. It combines CoinGecko Onchain market data with verified pool reserves to flag observable peg and liquidity stress within the polling interval.**

Deployment and demo links will be added after the Vercel deployment is available.

> **Attribution:** CoinGecko-derived market data is credited as **Data by CoinGecko API** throughout the dashboard, API responses, and generated briefs.

## Screenshots / Preview

Screenshots will be added after deployment and must not expose credentials or non-public reserve addresses.

## Why it matters and who it serves

| User | Decision support |
|---|---|
| Stablecoin issuers | Review observed peg and reserve stress, authority/concentration context, redemption readiness, and weekly protocol-risk reporting. |
| Lending/borrowing protocols, vault curators, and risk analysts | Compare stablecoin evidence, collateral marks, liquidity conditions, oracle coverage, and economic guardrail prompts. |
| Peg/depeg scenario analysts | Inspect multi-signal status, replay episodes, evidence coverage, and explicit Unknown states rather than relying on a single price alert. |

Combining DEX price, stable-pool reserve skew, liquidity change, oracle health, and holder concentration can distinguish market-price movement from reserve, oracle, and concentration conditions. A single price alert cannot show which supporting evidence is available or missing.

This is an informational monitor for issuer, lending/borrowing, vault-curation, and depeg-risk review. It **flags** measured conditions within the polling interval; it is **not exploit detection, not insurance, cannot guarantee loss prevention, and cannot move funds**. Reserve scans are read-only and do not connect or sign with a wallet. Price-impact depth and depeg-haircut scenarios are estimates, not executable quotes or forecasts.

## Economic Exploit-Logic & Protocol Guardrails

The deterministic guardrail classifier maps observed evidence to potential economic or logic-failure patterns and review prompts. It does not inspect smart-contract code and does not claim that an exploit or loss has occurred.

| Potential pattern | Example protocol / issuer review |
|---|---|
| **Oracle-Lag Borrow Arbitrage** | When fresh oracle age/spread is elevated, or stable-pool skew builds while the DEX price signal remains Normal, lending protocols can review minimum-of-DEX-and-oracle collateral marks or borrow-cap restrictions; issuers can review mint/redeem operations against the divergence. |
| **Liquidation Exit-Liquidity Trap** | A comparable 24-hour liquidity decline or elevated stable-pool skew may warrant reviewing maximum LTV, supply/borrow caps, liquidation incentives, and issuer redemption capacity. |
| **Canary-Pool Pre-Depeg Drain** | Designated-canary or sub-$100k reserve skew may warrant heightened monitoring and redemption-queue review. |
| **Concentration & Authority Tail Risk** | A positive top-10 holder-share delta or registry metadata reporting active mint/freeze authorities may warrant vault isolation, concentration review, and authority-control review. |
| **Normal Baseline** | A Normal overall status supports routine, institution-approved lending LTV and issuer mint/redeem operations; any Unknown guardrail vector remains unassessed. |

Stale or missing evidence remains **Unknown**, never clear. Authority states are registry metadata. These guardrails are decision support only—not smart-contract audits, exploit findings, or guarantees of loss prevention.

## How CoinGecko API is used

CoinGecko Onchain API on `network: solana` is the primary market-data layer. The collector sends authenticated requests server-side using `COINGECKO_API_KEY`; the key is never exposed to browser code.

| Data purpose | Endpoint or configuration | Runtime use |
|---|---|---|
| Static asset and pool registry | Reviewed `collector/config/registry.json`; no per-run endpoint | Tracked mints and pool associations are configuration, not discovered on each scheduled poll. |
| Batch token prices | `GET /onchain/simple/networks/solana/token_price/{comma-separated-mints}` | Scheduled collector batches verified mints; responses are matched by exact mint address, not ticker name. |
| Token information and authority flags | `GET /onchain/networks/solana/tokens/{mint}/info` | Scheduled collector reads supported metadata, including mint/freeze authority state where returned. Missing fields remain unavailable. |
| Pool details, token-side price, liquidity, and volume | `GET /onchain/networks/solana/pools/{pool}?include=base_token,quote_token,dex` | Scheduled collector de-duplicates calls by tracked pool address and reads available token identity, USD liquidity, and 24-hour volume fields. |
| Top-holder concentration | `GET /onchain/networks/solana/tokens/{mint}/top_holders` | Scheduled collector derives the top-10 share where supported. Holder addresses are stripped from retained payloads; missing evidence is not treated as zero concentration. |
| Top-pool discovery (not scheduled) | `GET /onchain/networks/solana/tokens/{mint}/pools` | Not called by the scheduled collector; the production pool set comes from the static registry. |
| Historical replay candles (manual build only) | `GET /onchain/networks/solana/pools/{pool}/ohlcv/hour?aggregate=1&limit=1000&currency=usd&token={base|quote}` | Called only by the explicit replay-building task; hourly OHLCV is not fetched by scheduled collection or page views. OHLCV-only replays retain missing pool-skew, oracle, and holder signals as null and composite status as Unknown. |

The tracked token and pool registry is a reviewed static configuration, not discovered on each collection run. In particular, the `top_pools` endpoint is not called by the scheduled production collector. A separately configured 15-minute `cron-job.org` schedule dispatches the GitHub Actions collector workflow; the workflow's `*/10` GitHub cron is a fallback. The external scheduler configuration is not versioned in this repository. Scheduled calls batch token-price requests, fetch token information and top holders for tracked assets, and de-duplicate pool-detail requests by pool address. Retries are bounded, timestamps and sanitized source metadata are stored, and actual `started_at`/`completed_at` values are authoritative because scheduler timing can drift. Dashboard APIs use a short 30-second shared cache where applicable. The live weekly brief reads persisted Supabase observations directly and is returned with `no-store` headers.

Replay OHLCV collection is an explicit manual `collector/src/build_replays.py` operation, separate from the scheduled collector and browser/API requests. Pyth Hermes calls are enabled only when the server-side `PYTH_API_KEY` is configured; without it, the client logs the configuration gap and returns unavailable/null oracle observations. Do not interpret absence of that configuration as a zero spread or healthy oracle.

The CoinGecko megafilter is **not currently part of the production collection path**; monitored pool associations come from the verified project registry. All views and payloads presenting CoinGecko-derived data include the exact attribution **Data by CoinGecko API**.

## How Solana is used

The registry tracks seven verified Solana stablecoin targets: **USDC, USDT, PYUSD, USDS, USDG, USDe, and USD1**. Mint identity, decimals, and available authority metadata are validated before an asset or pool is used as scoring evidence.

- **SPL Token and Token-2022:** Helius JSON-RPC is used for read-only token-account and mint verification across the legacy SPL Token program and Token-2022. This is important for assets such as PYUSD and USDG that may use Token-2022.
- **Pool reserve verification:** The collector discovers pool-owned token vault accounts with `getTokenAccountsByOwner`, then reads account batches with `getMultipleAccounts`. Raw token amounts are converted using verified decimals and paired-token USD prices. Only verified stable-to-stable pools contribute to asset-level DEX price/liquidity aggregates and pool-skew evidence. Individual volatile-pair pool observations may be retained, but do not alter the stablecoin-level price or tracked stable-liquidity totals.
- **Collateral Stress:** A pasted Base58 protocol reserve/vault address is sent only in a POST body and read with `getTokenAccountsByOwner` across SPL Token and Token-2022. The lookup is rate-limited, no-store, read-only, and never written to Supabase or application logs. `/wallet-exposure` redirects to `/collateral-stress` for old links; no wallet connection, signing, or transaction submission exists.

Helius and Pyth are supporting verification sources. They do not fill missing CoinGecko market observations with invented values.

## Architecture

```text
CoinGecko Onchain API ──┐
Pyth Hermes REST ────────┼──> Python 3.11 collector / replay / weekly brief
Helius Solana RPC ───────┘                 │
                                           │ DATABASE_URL_SESSION
                                           │ IPv4 Session Pooler :5432, SSL
                                           v
                                  Supabase PostgreSQL
                                           │
                                           │ DATABASE_URL
                                           │ IPv4 Transaction Pooler :6543, SSL
                                           │ prepared statements disabled
                                           v
                                    Next.js App Router
                          ┌────────────────┼─────────────────┐
                          │                │                 │
                    Dashboard APIs   Collateral Stress   Weekly Brief
                          │                │                 │
                          └────────────── UI ────────────────┘
                           Overview · Asset Detail · Replays
                             Methodology · Protocol Risk · Data Credits
```

The Python collector and Next.js app are independently runnable. Collector/migration connections use `DATABASE_URL_SESSION` on port `5432`; Next.js/Vercel server routes use `DATABASE_URL` on port `6543`, require SSL, and disable prepared statements for PgBouncer transaction pooling. Credentials are server-side only.

## Peg-health scoring overview

Methodology **v1.1** computes a 0–100 health score (higher is healthier) over available observations, renormalizing optional signal weights when evidence is missing.

| Signal | Weight | Evidence |
|---|---:|---|
| Price Deviation | 35% | Liquidity-weighted DEX price relative to `$1.00`. |
| Pool Skew | 25% | Liquidity-weighted inventory imbalance in verified stable-to-stable pools, with per-pool baseline-relative z-scores where history is sufficient. |
| Liquidity Drop | 15% | Comparable 24-hour change in tracked pool liquidity/reserves. |
| Oracle Health | 15% | Fresh Pyth age and confirmed DEX/oracle spread. |
| Holder Concentration | 10% | Change in top-10 holder share when current and comparable observations exist. |

Price Deviation and eligible Pool Skew are core evidence. If either is missing or stale, the score is null and status is **Unknown**, never Normal. Only price deviation of at least 1.50% or a confirmed fresh DEX/Pyth spread of at least 1.00% unilaterally forces Critical. Solana CLMM skew uses liquidity weighting, a 24-observation/24-hour pool-specific baseline, bootstrap caps, and a `$100,000` minimum pool threshold for top-level scoring; smaller pools are canaries only. Alerts require two consecutive eligible readings, use recovery hysteresis, and apply per-severity cooldowns.

For detailed formulas, inclusive thresholds, alert recovery rules, and data caveats, see [`docs/SCORING_METHODOLOGY.md`](docs/SCORING_METHODOLOGY.md).

## Relation to prior work

### Empirical comparison with `Stablecoin-Monitor-v1`

The prior Ethereum USDe monitor's telemetry review recorded the following operational outcomes:

| v1 observation | Finding | Engineering implication |
|---|---|---|
| Collection window | 179 snapshots over 42.1 days, October 12–November 23, 2026 | Store real capture and run timestamps; do not infer continuous coverage from a nominal schedule. |
| GitHub cron reliability | 17.7% workflow completion, with a 5h 27m median gap | Use an external 15-minute `cron-job.org` dispatch with a GitHub cron fallback, and expose actual collector cadence/coverage. |
| USDT Strategic Reserves alerting | 100% false-positive alert rate while the observed baseline ranged from 81–92% | Calibrate pool imbalance against each pool's own baseline instead of treating a high static reserve share as stress by itself. |
| October 30 Chainlink freeze | An 18.5-hour event was missed by a static 0.5% spread threshold | Keep multi-signal evidence and historical replay; document that polling and thresholds can still miss events. |

These are historical findings from the v1 telemetry review, not measurements produced by this Solana application. The underlying v1 records are not bundled in this repository, so the figures cannot be independently recomputed from this codebase.

`Solana-Stablecoin-monitor` is a **brand-new codebase built from December 1, 2026 onward**, inspired by the earlier Ethereum USDe peg monitor, with zero reused legacy code. Its new work includes:

- CoinGecko Onchain API as the primary Solana market-data layer.
- Solana stablecoin registry and verified SPL Token / Token-2022 pool-vault decoding.
- Baseline-relative, liquidity-weighted CLMM skew calibration.
- Supabase Postgres snapshots and auditable collector run timestamps.
- Next.js dashboard, read-only Collateral Stress scanner, historical replay pipeline, and automated Weekly Protocol Risk Brief.

## Local setup and verification

### Prerequisites and environment

- Python **3.11+** and Node.js supported by the pinned Next.js release.
- Supabase PostgreSQL with the required schema and least-privilege pooler credentials.
- CoinGecko Analyst API credentials for collection/replay generation and Helius RPC credentials for Solana verification.

Copy the example file to a local, ignored root `.env` and populate only the values you need. **Never commit `.env` or use `NEXT_PUBLIC_*` for credentials.**

```powershell
Copy-Item .env.example .env
```

Collector and migrations require `DATABASE_URL_SESSION` (Session Pooler, port `5432`, SSL). The web server requires `DATABASE_URL` (Transaction Pooler, port `6543`, SSL). The root `.env` is ignored by Git; the web app may also load it for local development.

### Python collector

From the repository root in PowerShell:

```powershell
py -3.11 -m venv collector\.venv
collector\.venv\Scripts\Activate.ps1
python -m pip install -r collector\requirements.txt
python collector\src\migrate.py
python collector\src\seed_registry.py
python collector\src\collect.py
python collector\src\weekly_brief.py
python -m pytest -v collector\tests
```

`weekly_brief.py` writes the latest generated Markdown to `collector/data/briefs/latest_brief.md`. It reports actual run timestamps and stored evidence; missing values remain null/unavailable.

### Next.js dashboard

In a second terminal:

```powershell
Set-Location web
npm install
npm run dev
```

Open `http://localhost:3000`. The `/brief` page and `GET /api/brief` query live Supabase data at request time. The Copy Markdown control copies the displayed report; scanned reserve addresses are never stored. To verify the frontend:

```powershell
npm run lint
npx tsc --noEmit
npm run build
```

### Vercel deployment notes

Deploy the `web/` directory as the Vercel project root. Configure `DATABASE_URL` (Transaction Pooler, port `6543`, SSL) and `SOLANA_RPC_URL` as server-side environment variables for the application routes that need them. Do not define provider/database secrets as `NEXT_PUBLIC_*`. Python collection remains a separate scheduled GitHub Actions workload and must receive `DATABASE_URL_SESSION` and its provider credentials from GitHub Actions Secrets. A real production URL and demo video should replace the placeholders at the top after deployment and recording.

## Privacy, security, and attribution

- `.env` and `.env.*` are ignored; `.env.example` contains empty placeholders.
- Collateral Stress reserve-address scans are ephemeral, read-only, rate-limited, POST-only, and `no-store`; no submitted address is persisted or logged.
- SQL uses parameterized values. Provider calls and privileged credentials remain server-side.
- Missing/stale evidence is not backfilled, interpolated, or converted to zero. A missing required signal produces Unknown.
- CoinGecko-derived views, payloads, and briefs show **Data by CoinGecko API**.
- Review [`docs/SECURITY.md`](docs/SECURITY.md) before publishing or configuring production credentials.

## License

See [`LICENSE`](LICENSE).
