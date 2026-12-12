---
name: Solana Stablecoin Peg-Health Monitor
description: A measured Solana risk terminal for attributable peg-health observations.
---

# Design System: Solana Stablecoin Peg-Health Monitor

## 1. Overview

**Creative North Star: "The Reserve Desk"**

The interface is a quiet, high-contrast dark-slate workspace for stablecoin issuers, lending/borrowing protocol and vault-risk operators, and peg/depeg scenario analysts. Its character is calculated, safety-conscious, and transparent: status is never separated from the observation and reason behind it.

The app uses one neutral sans-serif family for product UI and a self-hosted monospace companion for measurements, identifiers, and timestamps. Deep obsidian (`#0B0E14`) and dark slate (`#12161F`) carry the workspace; cobalt blue (`#2E5CB8`) is reserved for links, active information, primary chart lines, and focus; warm amber (`#F3A257`) marks highlights and watch thresholds. Semantic status colors communicate measured risk, not decoration.

## 2. Color tokens

Tokens are defined in `web/src/app/globals.css` using the dark hex palette and semantic aliases:

| Token | Value | Use |
|---|---|---|
| `--bg` (`--background`) | `#0B0E14` | Main workspace background |
| `--surface` | `#12161F` | Panels, KPI surfaces |
| `--surface-raised` | `#171C28` | Hover and interactive surfaces |
| `--surface-recessed` | `#090C11` | Navigation and inset areas |
| `--border` (`--line`, `--line-subtle`) | `#1E2433` | Panel boundaries, controls, separators |
| `--text` (`--ink`) | `#C9D1D9` | Primary text |
| `--ink-secondary` | `#9BA4B0` | Supporting values and prose |
| `--text-dim` (`--ink-muted`, `--unknown`) | `#6E7681` | Secondary labels, Unknown / Stale status |
| `--accent` (`--accent-deep`, `--chart-line`) | `#2E5CB8` | Links, focus, active information, primary chart lines |
| `--highlight` (`--watch`) | `#F3A257` | Highlights, reference bands, Watch status |
| `--positive` (`--normal`) | `#34D399` | Normal / Fresh status |
| `--warning` | `#BB7125` | Warning / Delayed status |
| `--negative` (`--critical`) | `#F87171` | Critical status |

**The Signal-Only Accent Rule.** Keep cobalt accent (`--accent`) to active navigation, links, focus, primary chart lines, and selected information. Semantic status colors (`--positive`, `--highlight`, `--warning`, `--negative`, `--text-dim`) are reserved for status and freshness data with translucent tinted backgrounds derived from each token. Status always has a text label and a shape cue; color is supplemental.

## 3. Typography

**UI family:** Geist Sans, self-hosted through `next/font`
**Data family:** Geist Mono, self-hosted through `next/font`

The sans family carries headings, controls, prose, and labels. Monospace is limited to prices, scores, timestamps, pool identifiers, and tabular measurements. Use tabular numerals wherever values are compared.

| Role | Treatment |
|---|---|
| Page title | 2rem, 620 weight, `-0.04em` tracking |
| Section title | 1.08rem, 600 weight |
| Panel title | 0.94rem, 570 weight |
| Body | 0.9375rem / 1.5 |
| Field label | 0.72rem, muted and compact |
| Data table | 0.75rem with tabular numerals |

Keep explanatory prose around 65–75 characters per line where layout allows. Data tables may remain denser and scroll horizontally rather than compressing measurement labels.

## 4. Layout and elevation

- Sticky top navigation uses a restrained second neutral surface and a semantic z-index of 20.
- Workspace content uses a 1512px maximum width with a consistent 4.2vw gutter, reducing at tablet and phone breakpoints.
- Overview uses a severity-sorted, three-column heat grid; tablet collapses to two columns and mobile to one.
- Asset detail uses a four-value measurement strip, four-pillar breakdown, two-column charts, and horizontally scrollable pool tables.
- Panels use a 1px subtle border and 11px radius. Hover states change border/surface, not layout or shadow.
- Shadows are reserved for chart tooltips; urgency is never represented by glow.

## 5. Component vocabulary

Implemented in `web/src/components/` and `web/src/app/globals.css`:

- `StatusBadge`: text status, a small status dot, and semantic border/background.
- `LastUpdated`: polls the public overview route every 30 seconds; reports the latest data timestamp or an unavailable state.
- `CopyAddress`: explicit clipboard action with confirmation state.
- `PriceCharts`: interactive price and score history; null observations remain gaps.
- Heat-grid asset cards: score or em dash, signal availability/breach counts, measurement pairs, and one-line evidence context.
- Tables: semantic headers, tabular measurements, horizontal overflow on narrow viewports.
- Phase 5 stubs: clear scope label and honest not-yet-available state.

All interactive controls have visible keyboard focus and hover affordance. Data-unavailable and empty states are explicit. Reduced-motion preferences disable smooth scrolling and transitions.

## 6. Accessibility and content rules

- Target WCAG 2.2 AA contrast; retain visible focus indicators and semantic headings.
- Never rely on status color alone. Status is also written out as text.
- Preserve `null` values as unavailable; do not make missing data look like zero or healthy.
- Keep estimated depth explicitly labeled as an approximation, never an executable quote.
- Attribute CoinGecko-derived information with the exact phrase **"Data by CoinGecko API"**.
- Use measured wording: the monitor flags observable stress within the polling interval; it is not exploit detection, insurance, or a mechanism to move funds.
- Collateral Stress is a read-only, paste-address reserve scan; no wallet connection or signing.

## 7. Do's and don'ts

### Do
- Keep the dashboard dense enough for operators while preserving readable labels.
- Place freshness and source context next to the evidence it describes.
- Let null and stale values remain visibly distinct from normal values.
- Use status color only to communicate status, not to decorate inactive surfaces.

### Don't
- Create promotional crypto trading dashboards, alarmist red-everywhere treatments, or decorative gradients.
- Use neon colors, flashy display fonts, or excessive shadows and corner rounding.
- Introduce wallet connection, signing, or fund movement.
- Present pool-depth estimates as firm quotes.
