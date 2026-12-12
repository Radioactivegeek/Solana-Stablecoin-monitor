# Scoring Methodology — Institutional Six-Pillar Model (v2.0)

**Version:** 2.0
**Status:** Implemented in `collector/src/scoring.py`
**Scope:** Deterministic, CoinGecko-only stablecoin risk scoring for Solana lending and issuer review.

This document is the source of truth for the 0–100 Peg-Health Score, status tiers, and deterministic protocol parameter recommendations. Higher score means healthier. Every value is derived from observed CoinGecko Onchain telemetry; missing values are preserved as `null` and never fabricated.

---

## 1. Observation and freshness

- One snapshot per asset per collector run, timestamped in UTC.
- Freshness window: **60 minutes**. Older snapshots yield `Unknown`.
- Future timestamps more than **60 seconds** ahead of the collector clock are treated as stale and yield `Unknown`.
- Missing price evidence yields `Unknown`. Missing optional-pillar evidence is renormalized and never treated as healthy.

---

## 2. The six pillars (total weight = 100%)

| # | Pillar | Weight | Availability requirement |
|---|---|---:|---|
| 1 | Peg Stability | 25% | Fresh reserve-weighted median DEX price |
| 2 | Exit Depth & Slippage Curve | 25% | Fresh verified stable liquidity |
| 3 | Liquidity Health | 20% | 24h volume and stable liquidity |
| 4 | Sell Pressure | 15% | Snapshot freshness (neutral default at zero trades) |
| 5 | Holder Risk | 10% | Top-20 holder list |
| 6 | Cross-Pool Spread | 5% | At least one verified pool price |

Pillar 1 is **core**: without a fresh price the composite score is `null` and status is `Unknown`.

### 2.1 Pillar 1 — Peg Stability (25%)

- `dex_price_usd` is the **reserve-weighted median** price across verified stable-to-stable pools, falling back to the token-level CoinGecko `price_usd`.
- From the latest 60 one-minute candles of the deepest representative stable pool:
  - `persistence_5m` / `persistence_15m` / `persistence_1h`: fraction of the last 5 / 15 / 60 candles where `abs(close − 1) > 0.5%`.
  - `lowest_low_30m`, `worst_dev_30m_bps` across the last 30 candles.
  - `recovery_minutes`: minutes after the worst breach in the last 60 candles until `close` returned within 10 bps of $1.00 (`0` if never breached).

```text
persistence_score = 100 × (1 − 0.7 × persistence_15m − 0.3 × persistence_1h)
```

Deviation anchors (bps):

| `peg_dev_bps` | Sub-score |
|---:|---:|
| 0 | 100 |
| 10 | 92 |
| 25 | 78 |
| 60 | 50 |
| 125+ | 0 |

Pillar score is `min(persistence_score, deviation_score)` so sustained historical depegs and an active current depeg both score accurately.

### 2.2 Pillar 2 — Exit Depth & Slippage Curve (25%)

Aggregate verified stable pool reserves (`total_stable_liquidity_usd`) and `active_pool_count`. Slippage is a constant-product estimate scaled by a documented CLMM concentration coefficient (`×100`) that converts concentrated stable-pair reserves into equivalent depth:

```text
effective_liquidity = total_stable_liquidity_usd × 100
slippage_pct(X)     = ((1 + 2X / effective_liquidity)² − 1) × 100
exit_depth(2%)      = (effective_liquidity / 2) × (sqrt(1.02) − 1)
```

Reported fields: `slippage_1m_pct`, `slippage_10m_pct`, `slippage_50m_pct`, `exit_depth_2pct_usd`, `reserve_decay_24h_pct` (0 when no v2.0 history exists).

Scoring by $10M slippage:

| `slippage_10m_pct` | Sub-score |
|---:|---:|
| ≤ 0.25% | 95–100 |
| ≤ 0.65% | 80–94 |
| ≤ 2.0% | 55–79 |
| > 2.0% | 15–54 |

`$1M` slippage ≥ 2.0% caps the pillar at 39. Reserve decay below −5% subtracts up to 20 points.

### 2.3 Pillar 3 — Liquidity Health (20%)

- `vol_to_liq_ratio = volume_24h_usd / max(total_stable_liquidity_usd, 1)` — Normal 0.01–0.10 → 90–100, Watch 0.10–0.25 → 65–89, Critical > 0.25 → < 50.
- `volume_surge_5m = volume_m5 / max(volume_24h / 288, 1)` — penalty above 3.0×.
- `active_pool_count` trend vs 24h prior (0 delta without 24h v2.0 history).

### 2.4 Pillar 4 — Sell Pressure (15%)

Aggregated 5m pool transactions:

- `sell_pressure_ratio = sells_m5 / max(buys_m5 + sells_m5, 1)` (neutral 0.50 → 95 when no trades observed).
- Bands: 0.40–0.60 → 85–100, 0.60–0.65 → 75–84, 0.65–0.75 → 50–74, > 0.75 → 0–49.
- `unique_seller_ratio = sellers_m5 / max(buyers_m5, 1)`.
- `coordinated_sell = volume_surge_5m > 3.0 AND price_change_m5 < −0.5%` caps the pillar at 45.

### 2.5 Pillar 5 — Holder Risk (10%)

- `non_exchange_top10_pct`: sum of top-10 holder percentages whose label is **not** an exchange/protocol (`binance`, `coinbase`, `kraken`, `bybit`, `okx`, `kucoin`, `gate`, `raydium`, `orca`, `meteora`, `kamino`, `jupiter`, `drift`, `marginfi`, `solend`, `save`, `vault`, `pool`, `amm`, `liquidity`).
- `exchange_share_pct`: exchange/protocol share within the top 20.
- `holder_churn_24h_pct`: change in non-exchange top-10 share vs ~24h prior (0 without history).

| `non_exchange_top10_pct` | Sub-score |
|---:|---:|
| < 15% | 90–100 |
| 15–25% | 60–89 |
| > 25% | 25–59 |

Accumulation churn subtracts up to 10 points.

### 2.6 Pillar 6 — Cross-Pool Spread (5%)

- `dispersion_bps` is the standard deviation of token price across verified stable pools, in basis points.
- **Glitch filter:** if `dispersion_bps > 10` while ≥ 80% of pools sit within ±15 bps of $1.00, `single_pool_glitch = true` and the pillar score is floored at 85.

---

## 3. Composite score and status

```text
score = Σ(weight_i × sub_score_i) / Σ(weight_i)   over available pillars
```

| Score | Status |
|---:|---|
| 90–100 | Normal |
| 75–89 | Watch |
| 50–74 | Warning |
| < 50 | Critical |
| n/a | Unknown |

A critical peg pillar unilaterally forces `Critical`.

---

## 4. Protocol parameter bands

| Tier | Max LTV | Liquidation threshold | Supply cap |
|---|---:|---:|---|
| Normal (90–100) | 90% | 95% | `10 × exit_depth_2pct_usd` |
| Watch (75–89) | 80% | 90% | `5 × exit_depth_2pct_usd` |
| Warning (50–74) | 60% | 80% | `2 × exit_depth_2pct_usd` |
| Critical (< 50) | 30% | 60% | `$0.00` |
| Unknown | `N/A` | `N/A` | `N/A` |

`immediate_escalation = true` when status is `Critical` and `sell_pressure_ratio > 0.75`.

---

## 5. Recovery hysteresis

- A downgrade is held until two consecutive recovery readings.
- **Healthy 90+ scores bypass held downgrades.**
- A previous snapshot older than 60 minutes does not hold the new status.

---

## 6. Alerts

- Alertable tiers: `Warning`, `Critical`.
- Persistence: two consecutive eligible readings.
- Cooldown: 60 minutes from the asset's latest alert.
- Warning → Critical escalation bypasses the cooldown.
- Alerts include observation time, asset, status, reason, score, and `Data by CoinGecko API`.

---

## 7. Historical replays

`collector/src/build_replays.py` builds one episode per asset from CoinGecko hourly OHLCV:

- Peg deviation is computed from candles; exit depth uses the verified pool's recorded reserve as a documented constant baseline.
- Liquidity health, sell pressure, holder risk, and cross-pool spread are unavailable in candle-only history and are renormalized.
- Alerts are emitted **only when severity escalates to a worse tier**; repeated Critical readings do not duplicate events.

---

## 8. Data sources

| Source | Use |
|---|---|
| CoinGecko Onchain API (`network: solana`) | Batch token attributes, verified pool reserves, 5m order flow, minute OHLCV, top holders, token info, hourly OHLCV for replays |
| Solana public RPC (`SOLANA_RPC_URL` or `https://api.mainnet-beta.solana.com`) | Read-only Collateral Stress balances in the web app |

All CoinGecko-derived surfaces include the exact attribution **Data by CoinGecko API**.

---

## 9. Limitations

- Flags observed stress within the polling interval; it does not detect exploits or prevent loss.
- Exit slippage is a documented constant-product + concentration estimate, not an executable quote.
- Pyth and raw AMM vault decoding are not used.
- Missing or stale evidence remains `Unknown` and is never treated as healthy.
- The monitor is read-only and cannot move funds.
