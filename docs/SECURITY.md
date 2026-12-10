# Security and Privacy

## 1. Threat model

This is a public hackathon repository and public analytics service. Assume source, docs, screenshots, workflow logs, issue comments, telemetry, browser bundles, and API responses can be read by anyone. The project handles provider credentials, database connection strings, a public Helius RPC URL/key, public-chain data, and submitted protocol reserve addresses. It does not require custody, signing, or private-key handling.

| Asset / boundary | Threat | Required control |
|---|---|---|
| CoinGecko, Pyth, Supabase, Helius credentials | Accidental commit, frontend leak, log leak, build artifact exposure | Secret stores; server-only variables; scans; inspect diffs and deployment output |
| Supabase data | Unauthorized write/read, SQL injection, credential overreach | TLS, least privilege, parameterized SQL, separate pooler modes, restricted route methods |
| Protocol reserve address input | Persistence, request logging, cache retention, address enumeration abuse | Ephemeral read-only request, no body logging, no persistence, rate limit, no-store |
| Provider responses | Malformed/adversarial text, incorrect units, stale or poisoned values | Strict schema/range/source validation; explicit provenance and freshness |
| Alert channels | Spoofed or excessive alert delivery, webhook leakage | Secrets in server environment; bounded retries; cooldown; redact logs |
| CI workflows | Secret exfiltration or compromised dependency/action | Minimal permissions, reviewed pinned actions, no untrusted PR secret exposure, dependency review |

## 2. Secret management

- A real `.env` is local-only and must never be committed. `.env.example` contains variable names, comments, and empty values only.
- Local development uses developer-owned environment variables or an ignored `.env`; do not paste credentials into source, docs, issues, fixtures, or chat.
- GitHub Actions receives only required values from GitHub Actions Secrets/Environment Secrets. Use separate least-privilege credentials per environment. Forked pull requests must not receive secrets.
- Vercel credentials belong in the corresponding Vercel Environment Variables scope, limited to server-side runtime where needed.
- Never create a `NEXT_PUBLIC_` variant for CoinGecko, Pyth, Supabase, or Helius keys. `NEXT_PUBLIC_` values are public build-time data.
- Avoid printing environment variables, full database connection strings, request authorization headers, or URLs containing API keys. Sanitize exceptions and telemetry.
- Rotate a secret immediately if exposure is suspected; removing the value from the latest commit is insufficient if it exists in Git history or logs.

## 3. Secret scanning and push gate

Configure both local pre-commit and CI scanning with **gitleaks** and/or **detect-secrets**. Scan tracked files, staged diffs, full history where possible, and generated build output. Findings must be investigated; do not dismiss a real credential as a false positive merely to pass CI.

Before every push, inspect `git diff --check`, `git diff --cached`, and `git status`; run the secret scanner against the proposed change. Leaked keys are an instant hackathon disqualification risk. This check is mandatory even if CI scanning exists. Never put actual keys into tests; fixtures use sanitized/recorded public response shapes.

## 4. Supabase and SQL

- Enforce SSL/TLS for all database connections.
- Collector and migrations use `DATABASE_URL_SESSION`, IPv4 Shared Pooler Session mode port `5432`.
- Next.js serverless routes use `DATABASE_URL`, IPv4 Shared Pooler Transaction mode port `6543`, with prepared statements disabled.
- Keep role permissions narrow: collector may write required telemetry; public API read access should be read-only and restricted to necessary tables/columns. Do not use service-role credentials in browser code.
- Use parameterized queries exclusively. Never construct SQL by string-interpolating symbols, request values, provider payloads, or addresses.
- Apply query and statement timeouts; paginate/bound history and replay outputs; avoid returning raw database rows without projection.
- Schema has no submitted reserve-address column. Avoid database query logs containing request parameters.

## 5. Collateral Stress endpoint

- Accept only a syntactically valid Solana Base58 public key of the expected decoded length (32 bytes). Reject malformed values before making RPC calls.
- Use read-only `getTokenAccountsByOwner` RPC calls; never request a signature, transaction, or wallet connection. Treat RPC output as untrusted and validate account owner, mint, token program, decimals, and amount shape.
- Rate-limit per client using a privacy-conscious mechanism and cap response size/provider calls. Do not use the submitted reserve address itself as a logged rate-limit key.
- Ensure request body, reserve address, RPC URL, returned account list, and address-derived identifiers are excluded from application logs, analytics, traces, exception reports, and persistent caches.
- Return `Cache-Control: no-store`; prevent CDN caching. Do not echo the address in errors or response payload.
- The canonical endpoint is `POST /api/collateral-stress`; the legacy `POST /api/wallet-exposure` handler remains compatible. Keep the request flow ephemeral and do not add database tables, columns, telemetry events, or fixtures for submitted addresses.

## 6. CoinGecko API terms and attribution

- Use the API within the current CoinGecko plan and applicable terms. Do not share API keys, resell raw API data, or describe raw provider data as proprietary.
- Show exact visible attribution **`Data by CoinGecko API`** on every UI screen, API payload, and generated brief displaying CoinGecko data.
- Respect endpoint and plan limits, keep keys server-side, and describe derived metrics as this project's calculations based on attributable source data.
- Review current CoinGecko terms/documentation before public launch; requirements can change.

## 7. Pyth Hermes API key

- Hermes price-update access requires a Pyth API key following the Pyth Core upgrade; use the `Authorization: Bearer` header only in server-side Python/Route Handler requests.
- Store `PYTH_API_KEY` in local ignored `.env`, GitHub Actions Secrets, or server-side Vercel Environment Variables as applicable.
- Never write the authorization header or token into probe fixtures, raw API logs, request URLs, or error output. A publicly discoverable feed ID does not imply live update access.
- If the key is missing or rejected, treat the oracle observation as unavailable; do not infer price from a feed ID or another provider.

## 8. Web, API, and operational controls

- Keep all third-party credentialed calls in Python or Next.js Route Handlers. Client code receives only the minimum public, validated response.
- Validate path/query/body input, cap ranges and result sizes, and return safe errors without stack traces or provider payload dumps.
- Set CORS deliberately; public dashboard data may be read-only, while collateral-stress address scans are rate-limited, POST-only, and no-store.
- Set security headers and avoid unsafe HTML rendering of provider-provided labels or metadata.
- For GitHub Actions, grant minimal `permissions`, pin third-party actions to reviewed commit SHAs, set job timeouts, and avoid shell execution of untrusted data.
- Keep raw API logs bounded and sanitized. Define retention before enabling raw payload storage; never log auth headers or submitted reserve addresses.
- Persist only endpoint paths or query-free `scheme://host/path` values in `raw_api_logs.endpoint`. Never store request query parameters; the collector scrubs existing legacy endpoints before the next collection run.

## 9. Release checklist

- [ ] Secret scanner passes on staged diff and repository history; no real `.env` is tracked.
- [ ] Search changed files and build artifacts for `NEXT_PUBLIC_` secrets and accidental key values.
- [ ] Production secrets are configured in GitHub/Vercel secret stores only.
- [ ] Database TLS, pooler ports, SSL mode, and least-privilege roles are verified.
- [ ] SQL inputs use parameters; wallet endpoint is read-only, no-store, rate-limited, and non-persistent.
- [ ] Attribution is present in all affected UI, JSON, notifications, and briefs.
- [ ] Logs and error paths contain no credential or scanned-address values.
- [ ] Deployment has no signing, transaction submission, or token transfer functionality.