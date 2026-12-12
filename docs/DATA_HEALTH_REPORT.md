# Data Health Report — v2.0 Live Verification

**Generated:** 2026-12-12 (UTC)
**Methodology:** v2.0 (four-pillar institutional model)
**Collector run:** `succeeded`, 7/7 assets scored
**Sources:** CoinGecko Onchain API (market, pool, exit depth, holder) + read-only Solana mint metadata

This report records the most recent live Supabase snapshot per active Solana stablecoin after running:

```bash
python collector/src/seed_registry.py
python collector/src/collect.py
python collector/src/build_replays.py
```

All values below are observed CoinGecko telemetry. No market value is inferred or backfilled. Exit depth is a constant-product estimate, not an executable quote.

---

## Live asset scores and protocol parameters

Snapshot captured at `2026-12-12T11:23:35Z`.

| Asset | Score | Status | DEX Price | Stable Liquidity | 1% Depth | 2% Depth | 5% Depth | Supply Cap | Max LTV / LT | Guardrail |
|---|--:|:--|--:|--:|--:|--:|--:|--:|:--|:--|
| PYUSD | 76.5 | Watch | 1.0007 | $18,106,117 | $45,153 | $90,082 | $223,566 | $900,824 | 80% / 85% | Monitor - Trim Max LTV |
| USD1 | 48.6 | Critical | 0.9939 | $10,090,187 | $25,163 | $50,201 | $124,589 | $0 | 0% / 0% | 0% LTV - Pause Borrows |
| USDC | 83.9 | Watch | 1.0009 | $47,667,511 | $118,872 | $237,158 | $588,576 | $2,371,576 | 80% / 85% | Monitor - Trim Max LTV |
| USDe | 34.7 | Critical | 1.0089 | $5,122,918 | $12,775 | $25,488 | $63,255 | $0 | 0% / 0% | Elevated Peg Volatility - Lower Max LTV |
| USDG | 79.4 | Watch | 1.0013 | $21,437,048 | $53,459 | $106,655 | $264,695 | $1,066,546 | 80% / 85% | Monitor - Trim Max LTV |
| USDS | 56.9 | Warning | 1.0001 | $668,501 | $1,667 | $3,326 | $8,254 | $16,630 | 65% / 72% | Thin Exit Depth - Cap Supply at $17K |
| USDT | 55.4 | Warning | 0.9966 | $3,389,043 | $8,452 | $16,861 | $41,846 | $84,307 | 65% / 72% | Thin Exit Depth - Cap Supply at $84K |

**Result:** 7/7 assets returned real numeric scores (0–100) with `methodology_version = 2.0`. No asset returned `Unknown`.

---

## Pillar availability

| Asset | Peg Stability | Exit Depth | Liquidity Contraction | Holder Concentration |
|---|:--:|:--:|:--:|:--:|
| PYUSD | Available | Available | Unavailable (no 24h v2 baseline yet) | Available |
| USD1 | Available | Available | Unavailable | Available |
| USDC | Available | Available | Unavailable | Available |
| USDe | Available | Available | Unavailable | Available |
| USDG | Available | Available | Unavailable | Available |
| USDS | Available | Available | Unavailable | Available |
| USDT | Available | Available | Unavailable | Available |

Liquidity Contraction (15%) is renormalized on the first day after the methodology switch because the prior 24h snapshot was produced by v1.1 over a different pool set. It populates automatically after 24 hours of v2.0 snapshots; comparing across the methodology change would fabricate a liquidity change.

---

## Notable observations

- **USDe and USD1 are Critical.** USDe's verified stable-pool DEX price is `$1.0089` (0.89% above peg) with `$25.5K` 2% exit depth; USD1 is `$0.9939` (0.61% below peg) with `$50.2K` depth. Both are set to 0% LTV and frozen supply.
- **USDC/USDG/PYUSD** are Watch: deep liquidity but 2% exit depth remains below the `$500K` Watch anchor, so max LTV is trimmed to 80% (fiat).
- **USDT/USDS** are Warning: 2% exit depth is `$17K–$3.3K`, so supply caps are halved and max LTV is 65%.
- Holder concentration inputs are high for USDe (99.9%), USD1 (98.2%), and PYUSD (83.0%), consistent with large treasury/issuer wallets in CoinGecko's top-holder list. These are reported, not treated as proof of risk.

---

## Replays

`collector/src/build_replays.py` produced 6 episodes with real simulated scores:

| Asset | Window (UTC) | Score Floor | Alerts |
|---|---|--:|--:|
| USDT | 2026-11-04 22:00 – 2026-11-05 22:00 | 30.1 | 24 |
| USDe | 2026-11-13 14:00 – 2026-11-14 14:00 | 7.5 | 21 |
| USD1 | 2026-11-27 19:00 – 2026-11-28 19:00 | 22.4 | 24 |
| PYUSD | 2026-12-04 11:00 – 2026-12-05 11:00 | 60.7 | 23 |
| USDS | 2026-12-04 11:00 – 2026-12-05 11:00 | 24.3 | 24 |
| USDe (live capture) | 2026-12-12 11:04 – 2026-12-12 11:23 | 34.7 | 1 |

Historical episodes score Peg Stability (35%) and Exit Depth (35%) from CoinGecko hourly OHLCV plus the verified pool's recorded reserve. Liquidity Contraction and Holder Concentration are held neutral and renormalized with an explicit caveat.

---

## Verification commands

```bash
python -m pytest collector/tests -q          # 56 passed
npm run lint                                  # clean
npx tsc --noEmit                              # clean
npm run build                                 # compiled successfully
```

**Attribution:** Data by CoinGecko API.
