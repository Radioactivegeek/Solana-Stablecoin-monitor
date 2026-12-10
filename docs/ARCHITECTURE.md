# System Architecture

## 1. Purpose and non-goals

The Solana Stablecoin Peg-Health Monitor collects timestamped market and verification observations, converts supported observations into transparent risk signals, and presents those signals as a public analytics dashboard. It is an informational monitoring tool: it flags conditions observed at polling time and does not prevent losses, guarantee a peg, provide investment advice, or detect exploits.

The first release is read-only. It does not connect a wallet, sign transactions, move tokens, or write to Solana. Collateral Stress accepts a protocol reserve/vault address for a one-time read-only lookup and must not persist or log that address. `/wallet-exposure` redirects to `/collateral-stress`.

## 2. System overview

```text
  CoinGecko Onchain API (network=solana)       Pyth Hermes REST
  prices, token info/mint & freeze flags,      price, confidence,
  top pools, pool data, OHLCV, top holders,    publish_time
  megafilter
               \                                  /
                \                                /
                 +------ Python 3.11 Collector -+
                 | cron-job.org 15m dispatch      |
                 | Actions */10 fallback         |
                 | actual started_at/completed_at|
                 | parse -> validate -> score   |
                 | bounded raw audit logging    |
                 +---------------+---------------+
                                 | DATABASE_URL_SESSION
                                 | IPv4 Shared Pooler :5432, SSL
             Helius Solana RPC --+ (read-only verification,
             vault fallback and SPL accounts)     |
                                                   v
                                  Supabase PostgreSQL
                             registry, runs, snapshots,
                             pools, holders, alerts, raw logs
                                                   |
                             DATABASE_URL, :6543 SSL,
                             prepared statements disabled
                                                   v
                               Next.js App Router routes
                       30–60s HTTP cache; server-side key proxy;
                       batch CoinGecko multi-endpoint requests
                      /              |                 \
             Dashboard Views      Alerts             Weekly Brief
        Overview heat grid    Telegram / Discord     generated Markdown
        Asset Detail (1/3/5% labelled impact-depth estimates)
        Collateral Stress (-1/-3/-5/-10% reserve haircut scenarios)
        Protocol Guardrails (economic logic decision support)
        Event Replays
        Methodology & Data Credits
```

### Provider responsibilities

| Provider | Primary responsibilities | Limits and interpretation |
|---|---|---|
| CoinGecko Onchain API | Primary Solana token/pool identity and market observations: price, token metadata and authority flags when available, top pools, pool data, OHLCV, holders, and megafilter discovery | Analyst plan credentials are server-side. Do not assume every endpoint or token supports every field. Cite `Data by CoinGecko API`. |
| Pyth Hermes REST | Independent oracle price, confidence interval, and publish time | Check feed identity, age, confidence, and nullability. Current Hermes update endpoints require a Pyth API key; keep `PYTH_API_KEY` server-side. Feed metadata may be discoverable without a key, but a feed ID alone is not a live price. It verifies/diverges from DEX observations; it does not fabricate missing DEX data. |
| Helius Solana RPC | Read-only fallback verification such as vault/token balances and public-address SPL token accounts | Apply strict response validation and RPC rate limits. No signing or transaction submission. Wallet lookups are ephemeral and must not be stored or logged. |

The CoinGecko “top holders” and megafilter data are optional. Missing holder data is an unavailable optional signal, not zero concentration. Mint/freeze authority state is metadata and a contextual risk indicator; it is not itself a peg score signal unless a future version defines and documents that contract.

## 3. Collector lifecycle and cadence

The intended production trigger is a `cron-job.org` schedule dispatching the GitHub Actions `workflow_dispatch` event every 15 minutes. The repository workflow also declares a `*/10` GitHub Actions schedule as a fallback. The external scheduler configuration is not versioned here, so only the in-repository fallback is directly auditable. Both schedules are subject to queueing and jitter; an expression is not evidence of actual polling time. Every run MUST record its actual UTC `started_at` at process entry and `completed_at` immediately before exit, including failed runs. Persist a `collector_runs` row with status, processed asset count, and a concise sanitized error summary.

Recommended run state sequence:

1. Create a run record (or retain a local run context and persist it as soon as DB is available) with actual `started_at`.
2. Fetch provider data in bounded batches; retain source, endpoint, HTTP status, and fetch timestamp in `raw_api_logs`, excluding secrets and submitted reserve addresses.
3. Validate response shape, source identity, timestamps, and numeric ranges. Preserve unknown/missing values as null.
4. Persist snapshots with their actual `captured_at`, source provenance, and run foreign key.
5. Compute status and evaluate persistence/cooldown rules using available snapshots only.
6. Dispatch alerts and record delivery outcome; finish the run with `completed_at` and a truthful status.

If Supabase is unavailable, the job must fail visibly and report that the run was not persisted; it must not claim a successful collection. Any transient retry must fit within the GitHub Actions job timeout and must not create duplicate alert transitions.

## 4. Data flow and API boundary

The database is the durable source for dashboard snapshots, history, alerts, and replay queries. Next.js Route Handlers are the only web-facing server proxy for authenticated provider calls. They must use the server-only environment and must not expose provider keys to client components. Prefer batched CoinGecko requests when the documented endpoint supports it; batching reduces request count but does not permit a response to mix asset identity or timestamps.

Use HTTP cache headers with a 30–60 second freshness window for public dashboard responses. The cache lifetime must be shorter than or consistent with the displayed freshness claim. Return `observed_at`, `stale_after`, and per-source freshness where applicable. A cache hit is not a new provider poll. Collateral Stress results are sensitive request context: mark responses `Cache-Control: no-store`, do not store them, and do not include the submitted reserve address in response analytics.

The five dashboard views are:

| View | Required content |
|---|---|
| Overview | Seven-asset health heat grid, score/status, observation age, source availability, and latest flagged reasons |
| Asset Detail | Price and score history, pool composition, oracle context, and clearly labelled 1% / 3% / 5% price-impact depth estimates; estimates are not executable quotes |
| Collateral Stress | Read-only SPL Token and Token-2022 reserve balance view and scenario table for -1% / -3% / -5% / -10% depeg haircuts per held stablecoin and portfolio total |
| Protocol Guardrails | Deterministic economic/logic pattern classification with lending/issuer review prompts; not smart-contract auditing or exploit detection |
| Event Replays | Historical observations run through the same versioned scoring engine, with missing history visible |
| Methodology & Data Credits | Formulas, thresholds, limitations, provider provenance, and visible CoinGecko attribution |

Every view/API response/generated brief displaying CoinGecko data includes exact attribution `Data by CoinGecko API`.

## 5. Rate-limit budget

The product plan supplied for this project specifies an Analyst allowance of **500,000 calls/month and 500 requests/minute**. Confirm current account entitlements and endpoint-specific limits against CoinGecko documentation before Phase 1 production probes; endpoint or account limits may differ. The high theoretical RPM is not a target request rate.

| Budget control | Initial rule |
|---|---|
| Scheduled collection | One consolidated poll per 10–15 minutes, plus explicitly budgeted discovery/history jobs |
| Monthly ceiling | Budget no more than 70% of the stated monthly allowance for planned scheduled reads; reserve at least 30% for retries, debugging, and deadline work |
| RPM ceiling | Shared limiter across workers; stay below 50% of the stated RPM ceiling unless endpoint documentation requires lower |
| Batching | Batch independent endpoint calls where supported; record request count per run and endpoint |
| History/OHLCV | Probe history depth once during registry research; request incremental ranges rather than repeatedly downloading full history |
| Over-limit response | Respect `Retry-After` when supplied, then exponential backoff; do not retry indefinitely |
| Monitoring | Track request count, 429/5xx counts, latency, and estimated monthly usage without logging credentials |

These are conservative operating controls, not a statement that all endpoints share one quota. The deployed implementation must adapt to documented endpoint-specific limits and the actual plan.

## 6. Retry, timeout, and degradation policy

Use bounded connect/read timeouts and a small finite retry budget for idempotent GET requests. On network errors, 408, 429, and transient 5xx, use exponential backoff with jitter and honor `Retry-After`. Do not retry permanent client errors (other than explicitly recoverable rate limits), invalid API keys, schema mismatch, or invalid request parameters. Avoid retrying a request after its budget or run deadline is exhausted.

| Failure | Required behavior |
|---|---|
| CoinGecko timeout, nulls, or provider error | Persist available source evidence only; keep missing DEX values null; mark core price/pool evidence `Unknown` if required or stale. Pyth may show independent context but cannot turn missing DEX data into Normal. |
| Pyth timeout, 401/403 (including missing API key), stale feed, or null | Preserve DEX assessment if core DEX evidence is fresh; mark oracle signal unavailable and renormalize optional signal weights. Show oracle unavailable/stale. A feed ID is not a substitute for a successful latest-price response. |
| Helius timeout or malformed response | Mark RPC verification/fallback unavailable. Do not replace missing balances with zero; use supported CoinGecko evidence where contractually appropriate. |
| Any single source returns partial values | Keep valid fields and null missing fields, with source-level freshness and provenance. Never discard an otherwise valid independent source wholesale. |
| All core price and pool evidence missing/stale | Emit `Unknown`, not Normal; do not make an alert that asserts a measured depeg. |
| Database unavailable | Surface run failure; do not silently hold stale snapshots as current or report success. |

Retries and fallback selection must be observable. Persist safe endpoint/status metadata, not request secrets or reserve-address input. A fallback is explicitly labelled by its source and cannot masquerade as primary data.

## 7. Risk estimates and communications

Pool depth outputs are estimates derived from the observed pool state and documented assumptions; label each 1% / 3% / 5% price-impact estimate and its timestamp. Collateral Stress haircut scenarios are arithmetic mark-to-market sensitivities, not predictions or liquidation advice. Alert text describes observed values, the poll time, and source age. Telegram, Discord, and weekly Markdown briefs carry the attribution whenever CoinGecko observations appear.

## 8. Prior-work relationship

This is a brand-new Solana build started after **December 1, 2026**. It is inspired by an earlier Ethereum USDe monitor, but this repository is a new implementation: do not copy legacy source code, schema, or undocumented assumptions. Credit the inspiration in the README, while documenting that Solana data sources, scoring validation, and implementation are independently built here. No prior repository or its code is a dependency.

## 9. Operational acceptance criteria

- A run records actual start/completion times even when delayed relative to cron.
- Every persisted observation has a source, run, UTC observation time, and nullable field semantics.
- The UI distinguishes current, stale, unavailable, and unknown evidence.
- The three provider failures can be tested independently without converting absent data into healthy values.
- API routes proxy secrets server-side and use the correct Supabase pooler URL.
- CoinGecko attribution is visible in all CoinGecko-derived UI, payload, and brief output.
