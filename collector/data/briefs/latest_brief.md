# Weekly Solana Stablecoin Protocol Risk Brief

For stablecoin issuers, lending and borrowing protocols, vault curators, and depeg risk analysts.

**Generated:** 2026-12-10 13:09 UTC

**Available collection window:** 2026-12-07 16:14 UTC — 2026-12-10 13:09 UTC (2.9 days of recorded collection)

## Executive Summary & Current Status

Current observed status across 7 tracked assets: Critical 0, Warning 1, Watch 5, Unknown 1, Normal 0. The report includes 1589 stored asset snapshots and 228 collector runs in the trailing seven-day query window.

| Symbol | DEX Price | vs. $1.00 | Tracked Liquidity | Stable-Pair Dominance | Peg-Health Score | Status | Freshness |
|:--|--:|--:|--:|--:|--:|:--|:--|
| USDC | $1.004439 | +44.39 bps | $1,084,756.13 | 76.33% | 54.7/100 | Warning | Fresh · 9s |
| USDT | $0.998816 | -11.84 bps | $5,840,177.96 | 76.33% | 81.2/100 | Watch | Fresh · 9s |
| PYUSD | $0.998748 | -12.52 bps | $18,042,058.47 | 58.70% | 95.1/100 | Watch | Fresh · 9s |
| USDS | $0.999870 | -1.30 bps | $672,781.15 | — | — | Unknown | Fresh · 9s |
| USDG | $0.998280 | -17.20 bps | $19,908,371.28 | 70.40% | 83.8/100 | Watch | Fresh · 9s |
| USDe | $0.994733 | -52.67 bps | $5,011,097.81 | 65.34% | 79.4/100 | Watch | Fresh · 9s |
| USD1 | $0.998904 | -10.96 bps | $10,103,186.61 | 65.60% | 87.8/100 | Watch | Fresh · 9s |

A stale, missing, inactive, or invalid-timestamp snapshot is shown as `Unknown` with no score. Delayed observations retain their recorded score/status but are not new market quotes.

## Protocol & Issuer Guardrail Review

Economic-pattern labels are decision-support only; they are not smart-contract audits, exploit findings, or guarantees of loss prevention.

- **USDC · Warning:** Thin Exit Depth — Tighten Caps.
- **USDT · Watch:** Oracle-Lag Watch.
- **PYUSD · Watch:** Canary-Pool Skew.
- **USDS · Unknown:** Concentration / Authority Review.
- **USDG · Watch:** Concentration / Authority Review.
- **USDe · Watch:** Concentration / Authority Review.
- **USD1 · Watch:** Oracle-Lag Watch.

## Notable Changes & Stress Events

Changes compare the first and last available non-null observations within the requested trailing seven-day window (2026-12-03 13:09 UTC onward). Missing endpoints are omitted, not filled.

### Largest DEX price shifts
- **USDe:** $0.999880 → $0.994733 (-51.47 bps).
- **USDS:** $1.003898 → $0.999870 (-40.28 bps).
- **USDC:** $1.000501 → $1.004439 (+39.37 bps).

### Largest tracked-liquidity shifts
- **USDC:** $7,896,757,900.83 → $1,084,756.13 (-$7,895,673,144.71; -100.0%).
- **USDG:** $21,326,532.74 → $19,908,371.28 (-$1,418,161.46; -6.6%).
- **PYUSD:** $18,927,200.67 → $18,042,058.47 (-$885,142.19; -4.7%).

### Largest stable-pair dominance shifts
- **USDC:** 100.00% → 76.33% (-23.67 percentage points).
- **PYUSD:** 75.64% → 58.70% (-16.94 percentage points).
- **USDe:** 81.57% → 65.34% (-16.22 percentage points).

### Triggered alerts (72 total in window)
- 2026-12-10 13:01 UTC — **USDe Warning** (Warning → Warning; score 79.3/100): health score threshold.
- 2026-12-10 12:01 UTC — **USDC Warning** (Warning → Warning; score 79.1/100): health score threshold.
- 2026-12-10 11:31 UTC — **USDT Warning** (Warning → Warning; score 64.9/100): health score threshold.
- 2026-12-10 11:16 UTC — **USDe Warning** (Warning → Warning; score 72.9/100): price_deviation.
- 2026-12-10 10:16 UTC — **USDe Warning** (Warning → Warning; score 73.1/100): price_deviation.
- 2026-12-10 09:31 UTC — **USDT Warning** (Warning → Warning; score 60.5/100): health score threshold.
- 2026-12-10 09:16 UTC — **USDe Warning** (Warning → Warning; score 70.5/100): price_deviation.
- 2026-12-10 09:01 UTC — **USDC Warning** (Warning → Warning; score 70.5/100): health score threshold.
- 2026-12-10 08:16 UTC — **USDT Warning** (Warning → Warning; score 64.8/100): health score threshold.
- 2026-12-10 06:46 UTC — **USDT Warning** (Warning → Warning; score 70.1/100): health score threshold.
- 2026-12-10 06:16 UTC — **USDe Warning** (Warning → Warning; score 63.0/100): price_deviation.
- 2026-12-10 05:31 UTC — **USDT Warning** (Warning → Warning; score 60.4/100): health score threshold.
- 2026-12-10 05:16 UTC — **USDe Warning** (Warning → Warning; score 64.5/100): price_deviation.
- 2026-12-10 05:01 UTC — **USDC Warning** (Warning → Warning; score 66.6/100): health score threshold.
- 2026-12-10 04:01 UTC — **USDe Warning** (Warning → Warning; score 66.1/100): price_deviation.
- 2026-12-10 03:46 UTC — **USDC Warning** (Warning → Warning; score 66.4/100): health score threshold.
- 2026-12-10 03:31 UTC — **USDT Warning** (Warning → Warning; score 66.8/100): health score threshold.
- 2026-12-10 03:01 UTC — **USDe Warning** (Warning → Warning; score 68.1/100): price_deviation.
- 2026-12-10 01:46 UTC — **USDe Warning** (Warning → Warning; score 64.5/100): price_deviation.
- 2026-12-09 20:46 UTC — **USDe Warning** (Warning → Warning; score 76.7/100): price_deviation.
- 2026-12-09 20:16 UTC — **USDT Warning** (Warning → Warning; score 62.3/100): health score threshold.
- 2026-12-09 19:46 UTC — **USDe Warning** (Warning → Warning; score 73.9/100): price_deviation.
- 2026-12-09 17:02 UTC — **USDC Warning** (Warning → Warning; score 72.2/100): health score threshold.
- 2026-12-09 16:01 UTC — **USDT Warning** (Warning → Warning; score 71.3/100): health score threshold.
- 2026-12-09 15:01 UTC — **USDC Warning** (Warning → Warning; score 73.5/100): health score threshold.
- Showing the latest 25 of 72 stored alerts.

## Collector Uptime & Data Coverage

- **Observed runs:** 228 (0 succeeded, 227 partial, 1 failed, 0 still marked running).
- **Observed polling cadence:** mean 18.2 minutes; median 14.8 minutes, calculated from differences between actual `started_at` timestamps.

| Signal | Available observations | Unavailable observations |
|:--|--:|--:|
| Price Deviation | 1575/1589 | 14/1589 |
| Stable-Pool Skew | 1328/1589 | 261/1589 |
| Liquidity Drop | 1043/1589 | 546/1589 |
| Pyth Oracle Health | 0/1589 | 1589/1589 |
| Holder Concentration | 1554/1589 | 35/1589 |

Signal availability is counted from stored `signal_scores_json` records; missing fields count as unavailable, never as zero or healthy. Pyth Oracle Health availability is the persisted oracle-signal observation. Pool Skew availability reflects the scored stable-pool reserve evidence.
The base Supabase `pools` schema does not persist per-pool vault-resolution state. This report therefore cannot distinguish an unresolved vault mapping from a provider/RPC null; both remain visible as unavailable Pool Skew rather than inferred reserves.

## Methodology & Disclaimer

The version 1.1 score is a weighted 0–100 health indicator. Price Deviation (35%) and verified Stable-Pool Skew (25%) are required; missing optional-signal weights are renormalized, and missing required evidence yields `Unknown` with a null score. Watch is shown in dashboard and brief status but does not trigger push alerts; Warning/Critical alerts require two consecutive readings and use recovery hysteresis. A 60-minute cooldown is checked against the asset's latest alert, with Warning-to-Critical escalation bypass.

Read the full [methodology](/methodology). Guardrails describe potential economic/logic failure patterns for protocol risk review; they are not smart-contract audits or exploit detection. This monitor flags stress within the polling interval, is not insurance, and cannot move funds. Changes are calculated from stored observations; they are not forecasts or executable liquidity quotes.

**Data by CoinGecko API**
