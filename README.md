# Solana Stablecoin Risk Monitor

A real-time monitoring terminal that tracks the peg stability, exit liquidity, and market health of 7 major Solana USD stablecoins (`USDC`, `USDT`, `PYUSD`, `USDS`, `USDG`, `USDe`, `USD1`) every 15 minutes. It turns live DEX and holder data into clear lending guardrails—Max LTV, Liquidation Threshold, and Safe Supply Cap—so teams can spot risk before thin liquidity creates bad debt.

## Links

- **Live Dashboard:** [Solana_stablecoin_monitor]([solana-stablecoin-monitor-sigma.vercel.app](https://solana-stablecoin-monitor-sigma.vercel.app/))
- **Demo Video:** `[Add walkthrough video URL]`

> **Attribution:** Data by CoinGecko API.

---

## Who Uses It & Why

- **Lending Protocols & Vault Curators:** Set safe collateral caps and Max LTVs, and know when to tighten or pause borrowing before shallow pools cause bad debt.
- **Stablecoin Issuers & Risk Analysts:** Catch peg drift, heavy sell flow, or rising wallet concentration early without digging through raw DEX pool data.

---

## How Risk Is Scored (Six Simple Pillars, 0–100)

Every tracked stablecoin receives a **0–100 Peg-Health Score** (higher is healthier). If price data is missing or older than 60 minutes, the monitor displays **`Unknown`** instead of guessing.

| Pillar | Weight | What It Measures |
|---|---:|---|
| **Peg Stability** | 25% | How close the DEX price stays to `$1.00` and how fast it recovers after small dips. |
| **Exit Depth & Slippage** | 25% | How much money can exit (`$1M`, `$10M`, `$50M`) without pushing the price down. |
| **Liquidity Health** | 20% | Daily trading volume relative to pool reserves and sudden volume spikes. |
| **Sell Pressure** | 15% | Recent buy vs. sell trade balance over the last 5 minutes. |
| **Holder Risk** | 10% | How much supply sits in large non-exchange wallets vs. exchange/protocol vaults. |
| **Cross-Pool Spread** | 5% | Whether all Solana DEX pools agree on the price (filters out single-pool glitches). |

---

## How Scores Map to Protocol Guardrails

| Score Range | Status | Max LTV | Liquidation Threshold | Recommended Supply Cap |
|---|---|---:|---:|---|
| `90–100` | **Normal** | `90%` | `95%` | `10×` 2% exit depth |
| `75–89` | **Watch** | `80%` | `90%` | `5×` 2% exit depth |
| `50–74` | **Warning** | `60%` | `80%` | `2×` 2% exit depth |
| `< 50` | **Critical** | `30%` | `60%` | `$0` (pause new borrows) |
| `Stale / Missing` | **Unknown** | `—` | `—` | No parameters recommended until fresh data arrives |

---

## What Is Inside the App

- **Overview (`/`):** Live ticker bar, top 3 risk spotlight cards, interactive 7-day price chart, and full 7-stablecoin comparison table.
- **Asset Detail (`/assets/[symbol]`):** Full 6-pillar breakdown, `$1M / $10M / $50M` exit slippage chart, order-flow & holder bars, and verified Solana pools.
- **Collateral Stress (`/collateral-stress`):** Paste any public Solana wallet or vault address (or click the Kraken, Binance, or Circle presets) to simulate `-1%`, `-3%`, `-5%`, and `-10%` depeg losses.
- **Event Replays (`/replays`):** Replays historical Solana stablecoin stress windows through the exact same scoring rules.
- **Weekly Brief (`/brief`) & Methodology (`/methodology`):** Copy-ready executive Markdown summary and a one-screen scoring reference.

---

## Architecture & Data Attribution

- **CoinGecko Onchain API:** Prices, pools, 1-minute OHLCV, order flow, and top holders.
- **Solana Public RPC:** Read-only SPL and Token-2022 reserve balances.
- **Python + GitHub Actions:** Automated 15-minute data collector and scoring pipeline.
- **Supabase Postgres:** Snapshot, pool, holder, and alert storage.
- **Next.js 16 + TypeScript + Recharts + `shadcn/ui`:** Dashboard UI and API routes.

*Data by CoinGecko API.*

---

## Run Locally

1. **Create your `.env` file** from the template and add your `COINGECKO_API_KEY`, `DATABASE_URL_SESSION` (port `5432`), and `DATABASE_URL` (port `6543`):

   ```bash
   cp .env.example .env
   ```

2. **Create a Python virtual environment and install collector dependencies:**

   ```bash
   python -m venv .venv
   # Windows PowerShell: .venv\Scripts\Activate.ps1
   # macOS / Linux:      source .venv/bin/activate
   pip install -r collector/requirements.txt
   ```

3. **Run the collector** (for a brand-new database, run `python collector/src/migrate.py` and `python collector/src/seed_registry.py` first):

   ```bash
   python collector/src/collect.py
   ```

4. **Install frontend dependencies:**

   ```bash
   cd web
   npm install
   ```

5. **Start the dashboard** and open `http://localhost:3000`:

   ```bash
   npm run dev
   ```

---

## Disclaimer

This is a read-only risk monitoring and decision-support tool—not financial advice, smart-contract auditing, insurance, or custody.
