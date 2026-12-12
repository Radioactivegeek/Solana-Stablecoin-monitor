# Weekly Solana Stablecoin Protocol Risk Brief

For stablecoin issuers, lending and borrowing protocols, vault curators, and depeg risk analysts.

**Generated:** 2026-12-12 16:51 UTC

**Available collection window:** 2026-12-07 16:14 UTC — 2026-12-12 16:51 UTC (5.0 days of recorded collection)

## Executive Summary & Current Status

Current observed status across 7 tracked assets: Critical 1, Warning 6, Watch 0, Unknown 0, Normal 0. The report includes 56 stored asset snapshots and 451 collector runs in the trailing seven-day query window.

| Symbol | DEX Price | vs. $1.00 | Tracked Liquidity | Stable-Pair Dominance | Peg-Health Score | Status | Freshness |
|:--|--:|--:|--:|--:|--:|:--|:--|
| USDC | $1.001679 | +16.79 bps | $48,399,801.61 | — | 73.4/100 | Warning | Fresh · 7m 11s |
| USDT | $0.998203 | -17.97 bps | $3,226,483.34 | — | 48.2/100 | Critical | Fresh · 7m 11s |
| PYUSD | $1.001669 | +16.69 bps | $18,121,067.60 | — | 61.2/100 | Warning | Fresh · 7m 11s |
| USDS | $1.000670 | +6.70 bps | $666,395.85 | — | 55.3/100 | Warning | Fresh · 7m 11s |
| USDG | $1.002662 | +26.62 bps | $21,420,583.49 | — | 69.9/100 | Warning | Fresh · 7m 11s |
| USDe | $1.001955 | +19.55 bps | $5,116,877.78 | — | 64.6/100 | Warning | Fresh · 7m 11s |
| USD1 | $1.001701 | +17.01 bps | $10,139,844.44 | — | 72.4/100 | Warning | Fresh · 7m 11s |

A stale, missing, inactive, or invalid-timestamp snapshot is shown as `Unknown` with no score. Delayed observations retain their recorded score/status but are not new market quotes.

## Protocol & Issuer Guardrail Review

Economic-pattern labels are decision-support only; they are not smart-contract audits, exploit findings, or guarantees of loss prevention.

- **USDC · Warning:** Thin Exit Depth — Cap Supply ($48.2M).
- **USDT · Critical:** Pause Borrows — Review Liquidation Incentives ($0).
- **PYUSD · Warning:** Thin Exit Depth — Cap Supply ($18.0M).
- **USDS · Warning:** Thin Exit Depth — Cap Supply ($663K).
- **USDG · Warning:** Thin Exit Depth — Cap Supply ($21.3M).
- **USDe · Warning:** Thin Exit Depth — Cap Supply ($5.1M).
- **USD1 · Warning:** Thin Exit Depth — Cap Supply ($10.1M).

## Notable Changes & Stress Events

Changes compare the first and last available non-null observations within the requested trailing seven-day window (2026-12-05 16:51 UTC onward). Missing endpoints are omitted, not filled.

### Largest DEX price shifts
- **USDe:** $1.008900 → $1.001955 (-69.45 bps).
- **USD1:** $0.996177 → $1.001701 (+55.24 bps).
- **USDG:** $1.000176 → $1.002662 (+24.86 bps).

### Largest tracked-liquidity shifts
- **USDC:** $47,699,261.54 → $48,399,801.61 ($700,540.07; 1.5%).
- **USDT:** $3,393,086.47 → $3,226,483.34 (-$166,603.13; -4.9%).
- **USD1:** $10,118,452.52 → $10,139,844.44 ($21,391.92; 0.2%).

### Largest stable-pair dominance shifts
- Insufficient comparable stable-pair observations to calculate a dominance shift.

### Triggered alerts (163 total in window)
- 2026-12-12 16:07 UTC — **USDC Warning** (Warning → Warning; score 74.0/100): liquidity_health, holder_risk.
- 2026-12-12 16:05 UTC — **USDT Critical** (Critical → Critical; score 41.4/100): exit_depth, liquidity_health, holder_risk, cross_pool_spread.
- 2026-12-12 16:05 UTC — **USDG Warning** (Warning → Warning; score 62.7/100): sell_pressure, holder_risk.
- 2026-12-12 16:05 UTC — **USDS Critical** (Critical → Critical; score 54.7/100): exit_depth, liquidity_health, holder_risk.
- 2026-12-12 16:05 UTC — **USD1 Warning** (Warning → Warning; score 66.3/100): exit_depth, holder_risk, cross_pool_spread.
- 2026-12-12 16:05 UTC — **PYUSD Warning** (Warning → Warning; score 67.7/100): exit_depth, sell_pressure, holder_risk.
- 2026-12-12 16:04 UTC — **USDe Critical** (Warning → Critical; score 44.7/100): peg_stability, exit_depth, holder_risk, cross_pool_spread.
- 2026-12-12 15:31 UTC — **USDe Warning** (Warning → Warning; score 66.3/100): price_deviation.
- 2026-12-12 14:31 UTC — **USDT Warning** (Warning → Warning; score 73.6/100): health score threshold.
- 2026-12-12 14:24 UTC — **USDe Critical** (Warning → Critical; score 33.0/100): peg_stability, exit_depth.
- 2026-12-12 14:16 UTC — **USDC Warning** (Warning → Warning; score 68.5/100): health score threshold.
- 2026-12-12 13:31 UTC — **USDe Warning** (Warning → Warning; score 73.0/100): price_deviation.
- 2026-12-12 13:01 UTC — **USDT Warning** (Warning → Warning; score 66.0/100): health score threshold.
- 2026-12-12 12:16 UTC — **USDe Warning** (Warning → Warning; score 67.8/100): price_deviation.
- 2026-12-12 12:01 UTC — **USDC Warning** (Warning → Warning; score 72.4/100): health score threshold.
- 2026-12-12 11:11 UTC — **USDS Warning** (Warning → Warning; score 53.4/100): exit_depth.
- 2026-12-12 11:11 UTC — **USD1 Warning** (Warning → Warning; score 57.5/100): exit_depth.
- 2026-12-12 11:04 UTC — **USDe Critical** (Warning → Critical; score 44.5/100): peg_stability, exit_depth.
- 2026-12-12 11:01 UTC — **USDe Warning** (Warning → Warning; score 67.8/100): price_deviation.
- 2026-12-12 10:16 UTC — **USDT Warning** (Warning → Warning; score 65.7/100): health score threshold.
- 2026-12-12 10:01 UTC — **USDC Warning** (Warning → Warning; score 67.3/100): health score threshold.
- 2026-12-12 09:46 UTC — **USDe Warning** (Warning → Warning; score 67.9/100): price_deviation.
- 2026-12-12 08:46 UTC — **USDT Warning** (Warning → Warning; score 69.0/100): health score threshold.
- 2026-12-12 08:01 UTC — **USDG Warning** (Warning → Warning; score 81.8/100): health score threshold.
- 2026-12-12 08:01 UTC — **USDe Warning** (Warning → Warning; score 65.2/100): price_deviation.
- Showing the latest 25 of 163 stored alerts.

## Collector Uptime & Data Coverage

- **Observed runs:** 451 (8 succeeded, 440 partial, 2 failed, 1 still marked running).
- **Observed polling cadence:** mean 16.1 minutes; median 14.7 minutes, calculated from differences between actual `started_at` timestamps.

| Signal | Available observations | Unavailable observations |
|:--|--:|--:|
| Peg Stability | 56/56 | 0/56 |
| Exit Depth & Slippage | 56/56 | 0/56 |
| Liquidity Health | 28/56 | 28/56 |
| Sell Pressure | 28/56 | 28/56 |
| Holder Risk | 28/56 | 28/56 |
| Cross-Pool Spread | 28/56 | 28/56 |

Signal availability is counted from stored `signal_scores_json` records; missing fields count as unavailable, never as zero or healthy. The six pillars are Peg Stability (25%), Exit Depth & Slippage Curve (25%), Liquidity Health (20%), Sell Pressure (15%), Holder Risk (10%), and Cross-Pool Spread (5%).
Historical and OHLCV-only captures do not contain 24h liquidity contraction or holder concentration; those pillars remain unavailable and their weights are renormalized rather than inferred.

## Methodology & Disclaimer

The version 2.0 score is a Gauntlet/Chaos Labs-aligned 0–100 health indicator. Peg Stability is required; missing optional-pillar weights are renormalized, and missing or stale price evidence yields `Unknown` with a null score. Each asset also carries deterministic protocol parameters by risk band: 90/95 Normal, 80/90 Watch, 60/80 Warning, 30/60 Critical max LTV and liquidation threshold, with a supply cap sized to 10x, 5x, or 2x the 2% exit depth. Watch is shown in dashboard and brief status but does not trigger push alerts; Warning/Critical alerts require two consecutive readings and use recovery hysteresis. A 60-minute cooldown is checked against the asset's latest alert, with Warning-to-Critical escalation bypass.

Read the full [methodology](/methodology). Guardrails describe potential economic/logic failure patterns for protocol risk review; they are not smart-contract audits or exploit detection. This monitor flags stress within the polling interval, is not insurance, and cannot move funds. Changes are calculated from stored observations; they are not forecasts or executable liquidity quotes.

**Data by CoinGecko API**
