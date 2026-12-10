# Product

## Register

product

## Platform

web

## Users

The primary users are stablecoin issuers, lending and borrowing protocols (including vault curators and risk analysts), and peg/depeg scenario analysts. They compare seven tracked Solana stablecoins and associated pools to understand observable peg or liquidity stress, evidence coverage, and protocol guardrail prompts.

## Product Purpose

The monitor collects attributable market observations and verified on-chain pool reserve data, then presents a transparent, read-only view of peg health. Success means an operator can quickly distinguish a measured signal from unavailable evidence, understand why an asset is flagged, and inspect its recent history without mistaking an estimate for an executable quote.

## Positioning

A Solana-specific monitor that combines market data with verified pool reserves to flag peg-health and liquidity stress within the polling interval and support protocol risk review.

## Brand Personality

Calculated, safety-conscious, transparent. Product language is measured and evidence-led; it distinguishes observation, estimate, and unavailable data.

## Anti-references

- Promotional crypto trading dashboards, alarmist red-everywhere interfaces, and decorative gradients.
- Slop content, generic aesthetics, and average crypto, memecoin, or token-launch designs.
- Flashy or neon colors and flashy fonts.
- Sharp square or circular shapes; use restrained squircle forms instead.
- Excessive shadows or excessive corner rounding.
- Default component-library layouts without a deliberate fit to this product.
- Interactions that omit clear hover, focus, loading, or empty states.

## Design Principles

- Put the evidence and its freshness beside the status it supports.
- Preserve nulls and show unavailable signals explicitly; never make missing data look healthy.
- Use status color as a secondary cue, with labels and values carrying meaning independently.
- Keep estimates clearly distinct from observed values and executable quotes.
- Keep the dashboard read-only; it does not connect to a signer, sign transactions, or move funds. Collateral Stress inspects a submitted protocol reserve address only.

## Accessibility & Inclusion

Target WCAG 2.2 AA. Never rely on color alone to communicate status. Support keyboard navigation and visible focus indicators, maintain readable contrast, and respect reduced-motion preferences.
