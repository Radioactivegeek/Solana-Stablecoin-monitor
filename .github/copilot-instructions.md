# Copilot Instructions — Solana Stablecoin Peg-Health Monitor

These instructions are persistent repository guidance. Before changing database schema, scoring behavior, or API contracts, read the applicable document in `docs/` and keep implementation, tests, and documentation aligned.

## Monorepo architecture

| Area | Responsibility | Expected stack |
|---|---|---|
| `collector/` | Scheduled ingestion, normalization, scoring inputs, raw-source audit records, alert dispatch | Python 3.11+, `httpx`, `psycopg[binary]`, `pandas`, `pytest` |
| `web/` | Public dashboard, API proxy routes, wallet exposure read-only lookup | Next.js App Router, TypeScript, Tailwind CSS, Recharts |
| `docs/` | Architecture, schema, scoring, security, and build-plan source of truth | Markdown; update alongside contract changes |
| `.github/workflows/` | Scheduled collector and CI workflows | GitHub Actions; pin actions to reviewed immutable SHAs when implemented |

Keep the collector and web app independently deployable. Do not place API keys or privileged database credentials in browser bundles. Prefer small modules with explicit types and testable pure functions over coupling fetch, persistence, scoring, and rendering together.

## Database rules (Supabase)

- Python collector jobs and all schema migrations MUST connect using `DATABASE_URL_SESSION`, the Supabase IPv4 Shared Pooler in Session mode on port `5432`, with SSL required.
- Next.js/Vercel serverless route handlers MUST connect using `DATABASE_URL`, the Supabase IPv4 Shared Pooler in Transaction mode on port `6543`, with SSL required and prepared statements disabled for pooler compatibility.
- Do not silently fall back from one URL to the other. Validate the required variable at startup and fail with a safe, actionable error that does not print credentials.
- Use parameterized SQL for every value. Never interpolate user input or external API data into SQL strings.
- Schema changes are migration-first, reviewed against `docs/DATA_SCHEMA.md`, and safe to apply more than once where practical.

## Non-negotiable engineering guardrails

1. **Zero fabricated data.** Never invent, backfill, extrapolate, or interpolate missing market values. Preserve absent values as SQL `NULL` and JSON `null`; do not turn null into zero or a stale value into a current value. Missing or stale required evidence maps to explicit `Unknown`, never `Normal`.
2. **CoinGecko is core.** CoinGecko Onchain API on `network: solana` is the primary market-data layer. Pyth Hermes REST and Helius Solana RPC are supporting verification/fallback layers, not a reason to synthesize CoinGecko observations.
3. **Mandatory attribution.** Every UI screen, API payload, and generated brief that displays CoinGecko data MUST include the exact text `Data by CoinGecko API`. Preserve attribution when responses are transformed or cached.
4. **Strict secret isolation.** Never expose CoinGecko, Pyth, Supabase, or Helius credentials through `NEXT_PUBLIC_*`, client components, source maps, browser requests, or static files. External requests requiring credentials run only in Python or Next.js Route Handlers. Never commit a real `.env`.
5. **Wallet privacy.** Wallet Exposure is paste-address, read-only functionality; do not add wallet connect or signing. NEVER persist scanned wallet addresses in Supabase, server logs, analytics, traces, error reports, or fixtures. Validate Base58 public keys and avoid logging request bodies.
6. **Honest framing.** Use “flags” and “detects within the polling interval.” Never claim the monitor “prevents losses,” “spots immediately,” detects exploits, insures users, or guarantees market safety. Distinguish observed facts from estimates.
7. **Deterministic testing.** Every collector parser and scoring rule must have offline `pytest` unit tests using recorded, sanitized JSON fixtures under `collector/tests/fixtures/`. Tests must not require API keys, network access, or live market data.

## Stablecoin registry scope

Phase 1 must verify, rather than assume, the mint addresses, CoinGecko identifiers, Pyth feed identifiers, and top Solana pools for: **USDC, USDT, PYUSD, USDS, USDG, USDe, and USD1**. Confirm token program/decimals and source availability. Keep unverified registry entries inactive or explicitly unresolved; never guess mint addresses.

## Source-of-truth and data handling

- Read `docs/ARCHITECTURE.md` before changing component boundaries or source responsibilities.
- Read `docs/DATA_SCHEMA.md` before editing a migration or route payload.
- Read `docs/SCORING_METHODOLOGY.md` before changing signal formulas, score/status behavior, alert persistence, or replay logic.
- Read `docs/SECURITY.md` before adding credentials, wallet handling, external integrations, or deployment behavior.
- Keep timestamps in UTC and retain source provenance. GitHub Actions cron times are approximate; persist actual collector start and completion timestamps.
- Cache only responses that have a defined freshness window. Never make a stale cache look current; expose observation and freshness metadata.
- Treat every API response, token name, pool label, and RPC result as untrusted input. Validate shape, ranges, and source identity before use.
- Keep raw API payload logging bounded and redact credentials, authorization headers, and wallet addresses. Do not log full request URLs if they contain secrets.
- No on-chain transaction signing or token movement belongs in this project. Helius calls are read-only.

## Implementation and review expectations

- Follow existing formatting and typing conventions; add focused tests for new behavior.
- Keep API responses stable and version-compatible with the contracts in `docs/DATA_SCHEMA.md`.
- Handle provider timeout, rate limit, malformed response, and partial/null fields explicitly. Do not broadly catch errors and return success-shaped data.
- Ensure any alert includes the observation time, affected asset, status, reason, source/freshness caveat, and attribution when it presents CoinGecko data.
- For UI changes, show `Unknown`, stale age, and missing evidence visibly; use accessible labels and avoid implying precision unsupported by inputs.
- Before completion, run the narrowest relevant tests and checks, inspect the diff for accidental secrets, and update the applicable docs.

## Mandatory End-of-Task Handoff Report

At the end of EVERY completed prompt/task, output a concise structured report with these exact sections:

1. **Completed:** Bullet list of files created/modified and features built.
2. **Stack / Endpoints / Tools Used:** Exact libraries, DB tables, and API endpoints actually called or wired.
3. **Verification & Test Results:** Exact commands run and pass/fail counts (or live probe results).
4. **Errors, Warnings & Limitations:** Any failed commands, rate limits, plan-gated endpoints, missing feeds, or workarounds used.
5. **Not Done / Deferred:** Anything skipped or needing human input before the next phase.

Never print API keys, tokens, or database passwords in the report.
