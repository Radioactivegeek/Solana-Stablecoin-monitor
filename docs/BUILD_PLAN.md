# Solo Build Plan

**Project:** Solana Stablecoin Peg-Health Monitor
**Hackathon:** Superteam “Long Tail: Analytics, Data & Media with CoinGecko Data”
**Execution window:** December 6–15, 2026 (nine elapsed days; ten calendar dates inclusive)
**Submission target:** December 15 by midday UTC; hard deadline December 15, 2026 at 23:59 UTC.
**Operating principle:** prioritize a correct, attributable, demoable end-to-end vertical slice. Keep buffer for provider and deployment failures.

Priority tags: **[Must-Have]** required for credible submission; **[Should-Have]** improves validation and polish; **[Could-Have]** implement only after Must-Haves are stable.

## Phase 1 — Registry and data proof (Dec 6–7)

**Deliverables**

- [Must-Have] Apply Supabase schema migration from `docs/DATA_SCHEMA.md`, using the Session pooler URL and SSL.
- [Must-Have] Build a small authenticated CoinGecko Analyst probe script that checks all seven target assets: USDC, USDT, PYUSD, USDS, USDG, USDe, USD1.
- [Must-Have] Verify each asset's Solana mint, decimals, CoinGecko token/pool mapping, top pool candidates, price/liquidity field semantics, and availability. Keep uncertain entries inactive; do not guess identifiers.
- [Must-Have] Probe top-holder endpoint availability and OHLCV history depth per candidate; document missing/limited data.
- [Must-Have] Seed registry and verified canary pools through a repeatable migration/seed process.
- [Should-Have] Record bounded sanitized JSON response fixtures and endpoint probe results.
- [Could-Have] Investigate CoinGecko megafilter for discovering newly relevant pools.

**Acceptance tests**

- Migration can be applied twice without failure and creates required indexes/constraints.
- All seven symbols have an explicit verified/unverified result; no unverified mint is marked active.
- Probe stores no credential and does not exceed documented plan/endpoint request budgets.
- OHLCV and holder coverage are reported as observed facts, including “unavailable.”

**Exit gate:** registry, field mappings, and gaps are documented. Do not begin scoring against assumed data shape.

## Phase 2 — Reliable collection (Dec 7–8)

**Deliverables**

- [Must-Have] Python 3.11 collector using `httpx`, `psycopg[binary]`, and explicit source adapters for CoinGecko, Pyth Hermes, and Helius read-only RPC.
- [Must-Have] Persist actual `started_at` and `completed_at`, partial/failure state, asset and pool snapshots, and sanitized raw API metadata.
- [Must-Have] Implement bounded timeouts, retries/backoff, rate limiting, null preservation, source freshness, and graceful degradation.
- [Must-Have] Add recorded JSON fixtures in `collector/tests/fixtures/` and offline `pytest` tests for all parsers and error cases.
- [Must-Have] Add GitHub Actions scheduled workflow, with cron targeted at 10–15 minute cadence and actual run timestamps as authoritative.
- [Should-Have] Add request-count/429/latency observability and one-run local CLI.
- [Could-Have] Add incremental OHLCV history backfill with strict bounded date ranges.

**Acceptance tests**

- `pytest` passes without credentials or network access.
- Missing/null provider fields remain null; stale/missing core price or pool evidence cannot produce Normal.
- Each source can independently timeout or return malformed data while other valid data survives.
- Workflow secret scope and DB URL selection follow `docs/SECURITY.md`.
- A failed database write is reported as failed, not a successful collection.

## Phase 3 — Scoring and alert reliability (Dec 8–9)

**Deliverables**

- [Must-Have] Pure, versioned scoring engine implementing `docs/SCORING_METHODOLOGY.md` signal mappings and normalized weights.
- [Must-Have] Rolling pool skew baseline with 24-hour/24-observation bootstrap behavior and logged absolute-threshold fallback.
- [Must-Have] Status overrides, two-reading persistence, recovery hysteresis, per-asset/severity cooldown, and immediate Warning→Critical escalation.
- [Must-Have] Telegram and Discord alert dispatchers with delivery state and sanitized errors.
- [Must-Have] Offline unit tests around every boundary, null/stale evidence, persistence, cooldown, recovery, and escalation.
- [Should-Have] Version methodology metadata in every snapshot and alert.
- [Could-Have] Alert formatting templates with optional source-health summary.

**Acceptance tests**

- Threshold tests cover exact equality and just-below/above boundaries.
- A Critical core signal cannot average to Normal.
- Missing required data yields Unknown/null score; missing optional data renormalizes weights.
- First breach does not fire; second consecutive breach does. Unknown resets the sequence.
- Critical escalation bypasses active Warning cooldown; failed delivery is not marked delivered.

## Phase 4 — Dashboard core (Dec 10–11)

**Deliverables**

- [Must-Have] Next.js App Router API routes for overview, asset detail, and methodology, matching the JSON contracts in `docs/DATA_SCHEMA.md`.
- [Must-Have] Overview heat grid for all seven registry entries, including Unknown/stale presentation.
- [Must-Have] Asset detail chart(s), signal context, pool listing, and labelled 1% / 3% / 5% price-impact depth estimates.
- [Must-Have] Methodology and Data Credits view with formulas, source limitations, and exact CoinGecko attribution.
- [Must-Have] Server-only secret proxying, Supabase transaction pooler configuration, prepared statements disabled, and 30–60s HTTP cache.
- [Should-Have] Responsive layout, accessible status labels, source freshness badges.
- [Could-Have] Exportable asset snapshot CSV, excluding any user data.

**Acceptance tests**

- API payloads match documented names/null semantics; unknown symbol returns 404.
- All active assets appear even with null observations.
- No secret is present in browser bundle or `NEXT_PUBLIC_*`.
- Cache lifetime is visible/consistent with response freshness, attribution is present, and no fabricated chart points are drawn.

## Phase 5 — Collateral stress and replay (Dec 12)

**Deliverables**

- [Must-Have] Collateral Stress read-only reserve-address endpoint/view with Base58 validation, RPC rate limit, no-store response, and no input persistence/logging.
- [Must-Have] Per-token and portfolio -1% / -3% / -5% / -10% loss scenario table with incomplete-data behavior and explicit estimate label.
- [Must-Have] Event Replay API/view that feeds ordered observations through the same versioned scoring engine, showing coverage and Unknown gaps.
- [Should-Have] Precision/recall/false-alarm metrics only where independent labels and sufficient samples exist.
- [Could-Have] Clearly labelled cross-chain Oct 30, 2026 USDe replay fallback if Solana history is short.

**Acceptance tests**

- Invalid protocol reserve input is rejected before RPC; valid request makes read-only calls only.
- Address is absent from response, DB, logs, traces, analytics, caches, and test fixtures.
- Missing balances/prices are never represented as zero.
- Replay does not use future data or interpolate gaps; cross-chain fallback is not represented as Solana proof.

## Phase 6 — Submission hardening (Dec 13–15)

**Deliverables**

- [Must-Have] Weekly Brief generator producing Markdown with source timestamps, uncertainty, limitations, and CoinGecko attribution.
- [Must-Have] Polished README covering project purpose, setup, “How CoinGecko API is used,” “How Solana is used,” limitations, architecture, screenshots/GIFs, and attribution to earlier Ethereum USDe monitor inspiration (without copied code).
- [Must-Have] Deploy public dashboard to Vercel and verify secrets are server-only.
- [Must-Have] Secret scanning audit, staged-diff check, end-to-end smoke test, and review of all public claims.
- [Must-Have] Record a concise demo video of no more than 3 minutes and submit before Dec 15 midday UTC.
- [Must-Have] Retain the remainder of Dec 15 as deployment/submission buffer before 23:59 UTC deadline.
- [Should-Have] Add screenshots/GIF illustrating overview, asset detail, wallet scenario, and methodology.
- [Could-Have] Include a small known-event replay if source data supports it and its limitations are clear.

**Acceptance tests**

- Fresh deployment loads, API responses are valid, stale/Unknown states render honestly, and CoinGecko attribution is visible.
- The collector schedule and actual timestamps are demonstrably distinct.
- Secret scan is clean; no real `.env` is tracked; push diff reviewed.
- README setup instructions work from a clean checkout with only documented prerequisites.
- Demo length <=3 minutes and submission occurs before target buffer closes.

## Daily risk controls and scope cuts

1. Provider identity/coverage is the primary schedule risk. If an asset lacks verified Solana pools, show it as `Unknown`/unverified instead of substituting an unrelated market.
2. If historical coverage is insufficient, make Event Replay show explicit coverage gaps; do not fabricate historical samples.
3. If alerts threaten core dashboard delivery, prioritize one reliable channel and document the second as incomplete rather than shipping untested dispatch.
4. Collateral Stress is read-only and privacy-sensitive. If no safe rate limit/no-store implementation is ready, disable the endpoint rather than persist or log submitted reserve addresses.
5. Cut Could-Have work first, then Should-Have polish. Do not cut attribution, source provenance, null semantics, secret scanning, or Unknown behavior.
