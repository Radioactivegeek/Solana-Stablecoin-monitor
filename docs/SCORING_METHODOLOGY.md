# Peg-Health Scoring Methodology

**Methodology version:** `1.1`
**Score meaning:** 100 = strongest observed health under available evidence; 0 = severe observed stress. It is an analytical indicator, not a probability of solvency, a safety guarantee, or financial advice.

## 1. Inputs, freshness, and null handling

Compute one snapshot at the collector observation time. Inputs are never interpolated or backfilled. The core evidence is a fresh liquidity-weighted Solana DEX price and at least one fresh, verified stable-to-stable pool observation with tracked liquidity of at least USD 100,000. Pool eligibility is established from the exact provider pool mints and Helius vault mints; both mints must belong to the verified stablecoin-mint registry. Ticker labels alone do not establish eligibility. If either core price or pool signal is missing, invalid, or stale, the overall result is `Unknown` and score is `null`. Pyth and holder concentration are optional signals; their absence does not itself force Unknown but their weights are renormalized over available signals.

Initial freshness defaults (make configurable only through documented policy): DEX/pool observations are stale after 20 minutes; Pyth is stale when older than twice the feed heartbeat or 60 seconds, whichever is stricter for the configured feed; holder data is considered current only for its actual provider observation time and does not reuse an older value as current. Always expose timestamps and staleness.

All percentages in formulas are percentage points unless noted. Clamp each signal score to `[0,100]`. A signal score is a health score: higher is healthier.

## 2. Signal weights and aggregation

| Signal | Base weight | Required? | Main observation |
|---|---:|---|---|
| Price Deviation | 35% | Yes | Absolute difference between liquidity-weighted DEX price and USD 1.00 |
| Pool Skew | 25% | Yes | Rolling pool-risk z-score plus worst-pool liquidity dominance |
| Liquidity Drop | 15% | Optional | 24-hour change in eligible pool reserves/liquidity |
| Oracle Health | 15% | Optional | Pyth age and DEX-oracle divergence |
| Holder Concentration | 10% | Optional | Change in top-10 holder share, in percentage points |

Let `A` be the set of fresh, available signals. The score is:

```text
PegHealth = round( sum(weight_i * health_i for i in A) / sum(weight_i for i in A), 1 )
```

Core gates are applied before aggregation: if Price Deviation OR Pool Skew is unavailable/stale, status is `Unknown` and score is `null`. For an unavailable optional signal, omit its term and renormalize by the sum of remaining available weights. Never substitute a score of 100 or 0 for missing evidence. If the denominator is zero, return Unknown.

Store per-signal availability, raw inputs, computed health score, original and normalized weights, threshold flags, freshness, and methodology version in `signal_scores_json`.

## 3. Signal functions and thresholds

The functions below provide exact, monotonic, piecewise-linear mappings. Threshold tiers are interpreted as inclusive. The penalty anchors are policy choices for version 1.0; status override rules below ensure severe signals cannot be hidden by averaging.

### 3.1 Price Deviation (35%)

Calculate liquidity-weighted DEX price across the eligible, verified pool set, then:

```text
d = 100 * abs(weighted_dex_price_usd - 1.00) / 1.00
```

`d` is absolute deviation in percent. Signal health:

| Deviation `d` | Health score |
|---:|---:|
| 0.00% | 100 |
| 0.10% | 90 |
| 0.30% | 75 |
| 0.75% | 50 |
| 1.50% | 0 |
| Between anchors | Linear interpolation |
| Above 1.50% | 0 |

Operational thresholds: **Watch ≥ 0.30%**, **Warning ≥ 0.75%**, **Critical ≥ 1.50%**.

The weighted price uses only fresh verified pool observations with usable liquidity weights. Do not weight missing liquidity as zero and do not use an oracle price as a substitute for missing DEX price. If no eligible DEX pool remains, the signal is unavailable.

### 3.2 Pool Skew (25%)

Only verified stable-to-stable pairs can contribute to pool skew. For each pair, Helius SPL token-account amounts are converted to UI token amounts using each mint's verified decimals, then valued in USD using the corresponding CoinGecko token prices:

```text
side_a_usd = ui_reserve_a * token_price_a_usd
side_b_usd = ui_reserve_b * token_price_b_usd
pool_inventory_imbalance_pct = 100 * max(side_a_usd, side_b_usd) / (side_a_usd + side_b_usd)
```

The value above is a per-pool inventory imbalance, not the pool's share of all market liquidity. The asset-level value `D` is the liquidity-weighted mean of `pool_inventory_imbalance_pct` across eligible stable pools with at least USD 100,000 tracked liquidity:

```text
D = sum(pool_inventory_imbalance_pct * pool_liquidity_usd) / sum(pool_liquidity_usd)
```

Volatile pairs (for example SOL/USDC, MONERO/USDC, or STELLAR/USDC) retain their price and liquidity observations but always have `dominance_pct = null` and cannot provide a pool-skew signal or baseline. Stable-pair pools below USD 100,000 remain visible as canary metadata, but cannot influence the top-level score, status, or overrides. If all resolved stable-pair pool evidence is below that minimum (or vault reserves/prices are unavailable), Pool Skew is unavailable and the core evidence gate yields `Unknown`; do not infer a balance from CoinGecko liquidity alone.

For each scoring-eligible pool, compute `z` from that pool's historical dominance compared with its own rolling baseline. Never mix pool identities into one baseline:

```text
z = (current_dominance - rolling_mean_dominance) / rolling_sample_stddev
```

Use at least **24 valid hourly observations spanning at least 24 hours** before activating z-score interpretation. Require nonzero finite standard deviation. Until then, use the liquidity-weighted absolute-dominance thresholds and record `bootstrap_mode: true`; null z-score is not z=0. When baseline is active, calculate z-score on a consistent cadence and pool identity; do not combine different pool identities into one baseline. The selected pool for the z-score is the eligible pool with the strongest valid positive z-score; if no baseline is active, select the pool with the greatest current imbalance.

Two independent sub-scores are calculated; signal health is their minimum (the more adverse evidence):

| Z-score `z` | Z sub-score |
|---:|---:|
| `z ≤ 1` | 100 |
| `1 < z < 2` | Linear 100 at z=1 to 75 at z=2 |
| `2 ≤ z < 3` | Linear 75 at z=2 to 50 at z=3 |
| `3 ≤ z < 4` | Linear 50 at z=3 to 0 at z=4 |
| `z ≥ 4` | 0 |

| Dominance `D` | Dominance sub-score |
|---:|---:|
| `D ≤ 60%` | 100 |
| `60% < D < 75%` | Linear 100 at 60 to 60 at 75 |
| `75% ≤ D < 85%` | Linear 60 at 75 to 0 at 85 |
| `D ≥ 85%` | 0 |

```text
PoolSkewHealth = min(ZHealth, DominanceHealth)  // if z baseline is active
PoolSkewHealth = DominanceHealth               // during bootstrap
```

Raw operational thresholds: **Watch z ≥ 2.0**; **Warning z ≥ 3.0 OR D ≥ 75%**; **Critical z ≥ 4.0 OR D ≥ 85%**. Pool-skew severity is capped before it can affect asset status: during bootstrap the pool-only tier cannot exceed **Watch**; with an active baseline, the pool-only tier cannot exceed **Warning**, and an absolute imbalance without `z ≥ 3` cannot elevate beyond **Watch**. A z-score of 4 or an absolute imbalance of 85% remains visible in raw threshold flags and signal health, but is not a unilateral Critical status. Sub-$100,000 pools are reported as canaries only.

### 3.3 Liquidity Drop (15%)

Use the 24-hour percentage change in comparable, monitored pool liquidity/reserves. Let `L` be the signed percentage change (negative is a drop). Do not compute a percentage change when the baseline is absent or zero.

| Change `L` | Health score |
|---:|---:|
| `L ≥ 0%` | 100 |
| `-20% < L < 0%` | Linear 100 at 0 to 75 at -20 |
| `-35% < L ≤ -20%` | Linear 75 at -20 to 50 at -35 |
| `-50% < L ≤ -35%` | Linear 50 at -35 to 0 at -50 |
| `L ≤ -50%` | 0 |

Operational thresholds: **Watch ≤ -20%**, **Warning ≤ -35%**, **Critical ≤ -50%**. A missing 24-hour baseline makes this optional signal unavailable.

### 3.4 Oracle Health (15%)

Use absolute percentage spread between fresh DEX weighted price and fresh Pyth price:

```text
s = 100 * abs(dex_price_usd - pyth_price_usd) / pyth_price_usd
age_ratio = oracle_age_sec / configured_feed_heartbeat_sec
```

Do not divide if Pyth price or heartbeat is missing/invalid. Determine score as the minimum of the age and spread sub-scores; when one dimension is unavailable, use the other dimension if it is valid and explicitly record the partial basis. If both are missing, the signal is unavailable.

| DEX/Pyth spread `s` | Spread sub-score |
|---:|---:|
| `s ≤ 0.10%` | 100 |
| `0.10% < s < 0.25%` | Linear 100 at 0.10 to 75 at 0.25 |
| `0.25% ≤ s < 0.50%` | Linear 75 at 0.25 to 50 at 0.50 |
| `0.50% ≤ s < 1.00%` | Linear 50 at 0.50 to 0 at 1.00 |
| `s ≥ 1.00%` | 0 |

| Oracle age ratio | Age sub-score |
|---:|---:|
| `age_ratio ≤ 1` | 100 |
| `1 < age_ratio < 2` | Linear 100 at 1 to 75 at 2 |
| `2 ≤ age_ratio < 4` | Linear 75 at 2 to 0 at 4 |
| `age_ratio ≥ 4` | 0 |

Operational thresholds: **Watch age ≥ 2× heartbeat OR spread ≥ 0.25%**; **Warning spread ≥ 0.50%**; **Critical spread ≥ 1.00%**. Age alone is Watch; stale feed is unavailable/stale and is not scored as a current observation.

### 3.5 Holder Concentration (10%)

Let `H` be the change in top-10 holder share, in percentage points, compared with the previous valid, comparable observation. Positive means concentration increased. A fresh top-10 observation and previous baseline are both required.

| Delta `H` | Health score |
|---:|---:|
| `H ≤ 0 pts` | 100 |
| `0 < H < 5 pts` | Linear 100 at 0 to 75 at +5 |
| `5 ≤ H < 10 pts` | Linear 75 at +5 to 0 at +10 |
| `H ≥ 10 pts` | 0 |

Operational thresholds: **Watch = informational increase above 0 pts**; **Warning ≥ +5.0 pts**; **Critical ≥ +10.0 pts**. Watch is informational and does not independently trigger an alert. If holder data or comparable baseline is unavailable, omit its weight and do not interpret absence as zero concentration.

## 4. Status tiers and overrides

Base score tier:

| Score | Base status |
|---:|---|
| 90–100 | Normal |
| 75–<90 | Watch |
| 50–<75 | Warning |
| 0–<50 | Critical |
| Score null, or a required core signal unavailable/stale | Unknown |

Signal tier and overrides are applied after the base score, before alert persistence:

1. Price Deviation at or above 1.50%, or a confirmed fresh DEX/Pyth spread at or above 1.00%, forces Critical. These are the only unilateral Critical overrides.
2. A Critical threshold on Pool Skew, Liquidity Drop, or Holder Concentration is retained in that signal's raw flags and health score but contributes at most Warning as an individual status override. A combined aggregate score can still reach Critical if multiple adverse signals jointly lower it below 50.
3. Else if any effective available signal is Warning, overall status is at least Warning.
4. Else if any effective available signal is Watch, overall status is at least Watch.
5. Else use the base score tier.
6. If price deviation is below 0.25% and Pool Skew is the only elevated signal, cap the overall result at Watch during bootstrap. With an active pool baseline, cap the pool-only result at Warning only when the selected pool has `z ≥ 3`; otherwise cap it at Watch. This prevents a CLMM's naturally changing inventory composition from creating asset-wide Critical on its own.
7. Required core data missing/stale always yields Unknown and null aggregate score, even if a remaining signal appears calm. Unknown is not Normal and is not assigned a numeric score.

The phrase “at least” means choose the more severe tier in ordering `Normal < Watch < Warning < Critical`. A critical price deviation can therefore never average down to Normal.

## 5. Alert anti-noise and recovery

Status calculation and alert delivery are separate. A status may change immediately in stored snapshots, while Warning/Critical notifications require persistence.

- Require **two consecutive eligible readings** at Warning or Critical before the first alert at that severity. An Unknown reading breaks the consecutive sequence because no current evidence is available.
- Per asset and severity, apply a **60-minute cooldown** after successful delivery. Persist `cooldown_until`. A failed channel delivery remains retryable and must not be recorded as delivered.
- An escalation from Warning to Critical bypasses cooldown immediately. Deduplicate the same severity during its cooldown. A new qualifying trigger reason may be included in the next eligible notification but must not defeat deduplication arbitrarily.
- Warning and Critical recovery use hysteresis. A status steps down only when all metrics that caused the current tier improve past the recovery margin for **two consecutive readings**. Recovery thresholds are 80% of the upward threshold magnitude (e.g. price deviation must fall below 0.24% to recover from Watch, below 0.60% from Warning, and below 1.20% from Critical). Pool dominance must fall at least 5 percentage points below its relevant tier boundary; z-score must fall 0.5 below the boundary. Liquidity drop must recover to 5 percentage points above its tier boundary. Oracle spread must recover at least 0.10 percentage point below its warning/critical boundary. Holder delta threshold recovery uses -1 point from the threshold boundary.
- A metric with missing/stale data cannot qualify as improved. If required core evidence becomes unavailable, publish Unknown without implying that risk recovered; do not generate a “back to normal” alert.
- Store prior status and breach count. On process restart, derive persistence/cooldown from durable snapshots/alerts rather than in-memory state alone.

Threshold-specific recovery margins must be encoded in tests alongside triggering boundaries. Where multiple signals caused a status, every active cause must clear its recovery boundary before stepping down.

## 6. Wallet Exposure scenario math

For each supported stablecoin holding `i`:

```text
holding_value_i = token_amount_i * observed_mark_price_usd_i
scenario_loss_i(p) = token_amount_i * observed_mark_price_usd_i * abs(p)
portfolio_total_usd = sum(holding_value_i for valid priced holdings)
portfolio_scenario_loss(p) = sum(scenario_loss_i(p) for valid priced holdings)
p ∈ {0.01, 0.03, 0.05, 0.10}  // labelled -1%, -3%, -5%, -10%
```

Losses are positive magnitudes representing an assumed price decline from the current marked value. If price or token amount is unknown, keep that holding's value/loss null and state incomplete coverage; never impute zero. Scenarios are not forecasts. Do not persist the public address, raw RPC response containing the address, or request-derived address hash.

## 7. Event replay validation

Replay uses the exact production scoring functions and a pinned methodology version. Process historical snapshots in timestamp order, maintaining only the history available before each observation for baseline, persistence, cooldown, and hysteresis. Do not use future data to calculate a rolling baseline. Missing intervals remain missing; a required-signal gap produces Unknown, not an interpolated score.

Report:

- Coverage = observed eligible intervals / expected polling intervals.
- Precision = true positive alerts / all positive alerts, only if event labels exist.
- Recall = true positive alerts / all labelled events, only if event labels exist.
- False-alarm rate = false positive alerts / all eligible non-event intervals, only where ground truth is independently labelled.
- Detection lag = first eligible flagged observation minus independently established event start. State interval resolution; do not claim immediate detection.

Label stress windows independently of the score being evaluated. Track false alarms, missed events, and confidence limitations. When Solana pool history is too short, a separately labelled **cross-chain Oct 30, 2026 USDe replay** may be used as a methodology fallback only if it uses recorded, attributable source data and the report clearly says it is cross-chain and not Solana validation. Do not mix its observations into Solana production history or present it as Solana evidence.
