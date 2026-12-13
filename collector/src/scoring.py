"""Versioned v2.0 CoinGecko-only six-pillar institutional Peg-Health scoring.

The model mirrors how tier-one DeFi risk curators (Gauntlet, Chaos Labs) size
lending markets on Solana:

    Pillar 1  Peg Stability                          25%
    Pillar 2  Exit Depth & Slippage Curve            25%
    Pillar 3  Liquidity Health                       20%
    Pillar 4  Sell Pressure                          15%
    Pillar 5  Holder Risk                            10%
    Pillar 6  Cross-Pool Spread                       5%

Scores are 0-100 where higher is healthier. Every observation is deterministic
and derived only from CoinGecko Onchain telemetry; no market value is inferred,
interpolated, or backfilled. Missing or stale evidence yields ``Unknown`` --
never ``Normal``.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

METHODOLOGY_VERSION = "2.0"
FRESHNESS_LIMIT = timedelta(minutes=60)
CLOCK_SKEW_TOLERANCE_SEC = 60.0

WEIGHTS = {
    "peg_stability": 25.0,
    "exit_depth": 25.0,
    "liquidity_health": 20.0,
    "sell_pressure": 15.0,
    "holder_risk": 10.0,
    "cross_pool_spread": 5.0,
}
SIGNAL_ORDER = tuple(WEIGHTS)
STATUS_RANK = {"Unknown": -1, "Normal": 0, "Watch": 1, "Warning": 2, "Critical": 3}

PEG_DEVIATION_ANCHORS = [
    (0.0, 100.0),
    (10.0, 92.0),
    (25.0, 78.0),
    (60.0, 50.0),
    (125.0, 0.0),
]
SPREAD_ANCHORS = [
    (0.0, 100.0),
    (5.0, 98.0),
    (10.0, 92.0),
    (25.0, 75.0),
    (50.0, 50.0),
    (100.0, 20.0),
]

# Solana stablecoin pools run $25K-$1M+ of verifiable 2% exit depth; these
# anchors map observed depth to institutional executable-liquidity bands.
EXIT_DEPTH_ANCHORS = [
    (0.0, 20.0),
    (25_000.0, 59.0),
    (25_000.0, 60.0),
    (100_000.0, 80.0),
    (250_000.0, 92.0),
    (1_000_000.0, 100.0),
]

# Organic CLMM turnover up to 0.50x reserves is healthy market depth, not a run.
LIQUIDITY_TURNOVER_ANCHORS = [
    (0.0, 100.0),
    (0.50, 90.0),
    (1.00, 75.0),
    (2.00, 55.0),
]

# CoinGecko leaves Solana program vaults/PDAs untagged, so a non-exchange
# top-10 baseline of 50%-85% of supply is expected rather than alarming.
HOLDER_CONCENTRATION_ANCHORS = [
    (0.0, 100.0),
    (50.0, 100.0),
    (85.0, 90.0),
    (93.0, 78.0),
    (100.0, 60.0),
]

WARNING_GUARDRAILS: dict[str, tuple[str, str]] = {
    "peg_stability": ("Peg Volatility", "Lower LTV"),
    "exit_depth": ("Thin Exit Depth", "Cap Supply"),
    "liquidity_health": ("Thin Liquidity", "Cap Supply"),
    "sell_pressure": ("High Sell Flow", "Tighten Caps"),
    "holder_risk": ("Holder Concentration", "Isolate"),
    "cross_pool_spread": ("Cross-Pool Spread", "Widen Buffers"),
}

# Stable-pair CLMM pools concentrate liquidity inside a narrow tick band, so raw
# reserve value understates executable depth by roughly two orders of magnitude.
# The multiplier converts pool reserves into a constant-product-equivalent depth;
# it is a documented model coefficient, never a market value.
CLMM_CONCENTRATION_MULTIPLIER = 100.0

TIER_PARAMETERS: dict[str, tuple[float, float, float]] = {
    # tier: (max LTV %, liquidation threshold %, exit-depth multiplier)
    "Normal": (90.0, 95.0, 10.0),
    "Watch": (80.0, 90.0, 5.0),
    "Warning": (60.0, 80.0, 2.0),
    "Critical": (30.0, 60.0, 0.0),
}
PILLAR_LABELS = {
    "peg_stability": "Peg Stability",
    "exit_depth": "Exit Depth & Slippage Curve",
    "liquidity_health": "Liquidity Health",
    "sell_pressure": "Sell Pressure",
    "holder_risk": "Holder Risk",
    "cross_pool_spread": "Cross-Pool Spread",
}
DISCLAIMER = (
    "Suggested parameters are deterministic decision-support estimates modeled on "
    "Gauntlet/Chaos Labs lending-market guidance. They are not smart-contract audits, "
    "exploit findings, or guarantees of loss prevention."
)


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _linear(value: float, anchors: list[tuple[float, float]]) -> float:
    ordered = sorted(anchors, key=lambda pair: pair[0])
    if value <= ordered[0][0]:
        return ordered[0][1]
    for (x0, y0), (x1, y1) in zip(ordered, ordered[1:]):
        if value <= x1:
            if x1 == x0:
                return y1
            return y0 + (value - x0) * (y1 - y0) / (x1 - x0)
    return ordered[-1][1]


def _clamp(value: float) -> float:
    return max(0.0, min(100.0, value))


def _tier_from_flags(*, critical: bool, warning: bool, watch: bool) -> str:
    if critical:
        return "Critical"
    if warning:
        return "Warning"
    if watch:
        return "Watch"
    return "Normal"


def _pillar(
    *,
    raw: dict[str, Any],
    score: float | None,
    tier: str | None,
    available: bool,
    **metadata: Any,
) -> dict[str, Any]:
    return {
        "available": available,
        "raw": raw,
        "score": round(_clamp(score), 2) if score is not None and available else None,
        "tier": tier if available else None,
        **metadata,
    }


def _rounded(value: Any, digits: int = 10) -> float | None:
    number = _number(value)
    return None if number is None else round(number, digits)


def _weighted_median_price(pool_prices: list[dict[str, Any]]) -> float | None:
    points: list[tuple[float, float]] = []
    for row in pool_prices:
        if not isinstance(row, dict):
            continue
        price = _number(row.get("price_usd"))
        weight = _number(row.get("liquidity_usd"))
        if price is not None and price > 0 and weight is not None and weight > 0:
            points.append((price, weight))
    if not points:
        return None
    points.sort(key=lambda pair: pair[0])
    total = sum(weight for _, weight in points)
    cumulative = 0.0
    for price, weight in points:
        cumulative += weight
        if cumulative >= total / 2.0:
            return price
    return points[-1][0]


def _fraction_of_candles_breached(
    candles: list[dict[str, Any]], window: int, threshold: float = 0.005
) -> float | None:
    closes = [
        _number(candle.get("close"))
        for candle in candles[-window:]
        if isinstance(candle, dict)
    ]
    valid = [close for close in closes if close is not None and close > 0]
    if not valid:
        return None
    breaches = sum(1 for close in valid if abs(close - 1.0) / 1.0 > threshold)
    return breaches / len(valid)


def _recovery_minutes(
    candles: list[dict[str, Any]], threshold: float = 0.001
) -> int | None:
    closes = [
        _number(candle.get("close"))
        for candle in candles[-60:]
        if isinstance(candle, dict)
    ]
    if not closes or any(close is None or close <= 0 for close in closes):
        return None
    deviations = [abs(float(close) - 1.0) for close in closes]
    worst_index = max(range(len(deviations)), key=lambda index: deviations[index])
    if deviations[worst_index] <= threshold:
        return 0
    for offset, deviation in enumerate(deviations[worst_index:]):
        if deviation <= threshold:
            return offset
    return len(deviations) - worst_index


def _peg_pillar(
    inputs: dict[str, Any], dex_price: float | None, snapshot_fresh: bool
) -> dict[str, Any]:
    candles = [
        candle
        for candle in (inputs.get("minute_candles") or [])
        if isinstance(candle, dict)
    ]
    price_available = snapshot_fresh and dex_price is not None and dex_price > 0
    deviation_bps = (
        round(abs(dex_price - 1.0) * 10_000, 10) if dex_price else None
    )

    persistence_5m = _fraction_of_candles_breached(candles, 5)
    persistence_15m = _fraction_of_candles_breached(candles, 15)
    persistence_1h = _fraction_of_candles_breached(candles, 60)
    lows = [
        _number(candle.get("low"))
        for candle in candles[-30:]
        if isinstance(candle, dict)
    ]
    valid_lows = [low for low in lows if low is not None and low > 0]
    lowest_low_30m = min(valid_lows) if valid_lows else None
    worst_dev_30m_bps = (
        round(max(abs(low - 1.0) for low in valid_lows) * 10_000, 4)
        if valid_lows
        else None
    )
    recovery = _recovery_minutes(candles)

    deviation_score = (
        _linear(deviation_bps, PEG_DEVIATION_ANCHORS)
        if deviation_bps is not None
        else None
    )
    persistence_score = (
        100.0 * (1.0 - 0.7 * persistence_15m - 0.3 * persistence_1h)
        if persistence_15m is not None and persistence_1h is not None
        else None
    )
    candidates = [
        value for value in (deviation_score, persistence_score) if value is not None
    ]
    score = min(candidates) if price_available and candidates else None

    flags = {
        "watch": (deviation_bps is not None and deviation_bps >= 25.0)
        or (persistence_15m is not None and persistence_15m > 0.2),
        "warning": (deviation_bps is not None and deviation_bps >= 60.0)
        or (persistence_15m is not None and persistence_15m > 0.5),
        "critical": (deviation_bps is not None and deviation_bps >= 125.0)
        or (persistence_15m is not None and persistence_15m >= 0.8),
    }
    tier = (
        _tier_from_flags(
            critical=flags["critical"],
            warning=flags["warning"],
            watch=flags["watch"],
        )
        if price_available
        else None
    )
    return _pillar(
        raw={
            "dex_price_usd": dex_price,
            "peg_dev_pct": (
                round(deviation_bps / 100, 6) if deviation_bps is not None else None
            ),
            "peg_dev_bps": deviation_bps,
            "persistence_5m": _rounded(persistence_5m, 6),
            "persistence_15m": _rounded(persistence_15m, 6),
            "persistence_1h": _rounded(persistence_1h, 6),
            "lowest_low_30m": _rounded(lowest_low_30m, 8),
            "worst_dev_30m_bps": worst_dev_30m_bps,
            "recovery_minutes": recovery,
            "candle_count": len(candles),
            "deviation_score": _rounded(deviation_score),
            "persistence_score": _rounded(persistence_score),
            "volatility_24h_pct": _number(inputs.get("volatility_24h_pct")),
        },
        score=score,
        tier=tier,
        available=price_available,
        threshold_flags=flags if price_available else {},
        basis=(
            "min_persistence_and_deviation"
            if persistence_score is not None
            else "deviation_only"
            if price_available
            else "unavailable"
        ),
    )


def exit_slippage_pct(exit_usd: float, liquidity_usd: float) -> float | None:
    """Constant-product price impact for an exit against aggregate pool reserves."""
    if exit_usd is None or liquidity_usd is None or exit_usd < 0 or liquidity_usd <= 0:
        return None
    return ((1.0 + 2.0 * exit_usd / liquidity_usd) ** 2 - 1.0) * 100.0


def exit_depth_usd(liquidity_usd: float, impact: float) -> float | None:
    """Constant-product exit capacity at a given price impact."""
    if liquidity_usd is None or liquidity_usd <= 0 or impact <= 0:
        return None
    return (liquidity_usd / 2.0) * (math.sqrt(1.0 + impact) - 1.0)


def _exit_depth_pillar(
    inputs: dict[str, Any], snapshot_fresh: bool
) -> dict[str, Any]:
    liquidity = _number(inputs.get("total_stable_liquidity_usd"))
    available = snapshot_fresh and liquidity is not None and liquidity > 0
    effective_liquidity = (liquidity or 0.0) * CLMM_CONCENTRATION_MULTIPLIER
    slippage_1m = exit_slippage_pct(1_000_000.0, effective_liquidity)
    slippage_10m = exit_slippage_pct(10_000_000.0, effective_liquidity)
    slippage_50m = exit_slippage_pct(50_000_000.0, effective_liquidity)
    depth_2pct = exit_depth_usd(effective_liquidity, 0.02)
    depth_score = (
        _linear(depth_2pct, EXIT_DEPTH_ANCHORS) if depth_2pct is not None else None
    )
    decay = _number(inputs.get("reserve_decay_24h_pct"))
    decay = 0.0 if decay is None else decay
    penalty = min(20.0, max(0.0, (-decay) - 10.0) * 0.8) if decay < 0 else 0.0
    score = (
        _clamp(depth_score - penalty)
        if available and depth_score is not None
        else None
    )
    flags = {
        "watch": score is not None and score < 92.0,
        "warning": score is not None and score < 80.0,
        "critical": score is not None and score < 60.0,
    }
    tier = (
        _tier_from_flags(
            critical=flags["critical"],
            warning=flags["warning"],
            watch=flags["watch"],
        )
        if available
        else None
    )
    return _pillar(
        raw={
            "total_stable_liquidity_usd": _rounded(liquidity),
            "effective_liquidity_usd": _rounded(effective_liquidity),
            "concentration_multiplier": CLMM_CONCENTRATION_MULTIPLIER,
            "active_pool_count": int(inputs.get("active_pool_count") or 0),
            "slippage_1m_pct": _rounded(slippage_1m, 6),
            "slippage_10m_pct": _rounded(slippage_10m, 6),
            "slippage_50m_pct": _rounded(slippage_50m, 6),
            "exit_depth_2pct_usd": _rounded(depth_2pct),
            "depth_score_pts": _rounded(depth_score, 4),
            "reserve_decay_24h_pct": _rounded(decay, 6),
            "reserve_decay_penalty_pts": round(penalty, 4),
        },
        score=score,
        tier=tier,
        available=available,
        threshold_flags=flags if available else {},
        basis="two_percent_exit_depth_anchors",
    )


def _liquidity_health_pillar(
    inputs: dict[str, Any], snapshot_fresh: bool
) -> dict[str, Any]:
    volume_24h = _number(inputs.get("volume_24h_usd"))
    volume_m5 = _number(inputs.get("volume_m5_usd"))
    liquidity = _number(inputs.get("total_stable_liquidity_usd"))
    available = (
        snapshot_fresh
        and volume_24h is not None
        and volume_24h >= 0
        and liquidity is not None
        and liquidity > 0
    )
    ratio = volume_24h / max(liquidity, 1.0) if available else None
    surge = (
        volume_m5 / max(volume_24h / 288.0, 1.0)
        if available and volume_m5 is not None
        else None
    )
    pool_delta = _number(inputs.get("pool_count_delta_24h"))
    pool_delta = 0.0 if pool_delta is None else pool_delta

    if ratio is None:
        base = None
    else:
        base = _linear(ratio, LIQUIDITY_TURNOVER_ANCHORS)

    surge_penalty = (
        min(20.0, max(0.0, (surge - 5.0) * 5.0)) if surge is not None else 0.0
    )
    pool_penalty = min(10.0, max(0.0, -pool_delta) * 3.0)
    score = _clamp(base - surge_penalty - pool_penalty) if base is not None else None
    flags = {
        "watch": score is not None and score < 90.0,
        "warning": score is not None and score < 75.0,
        "critical": False,
    }
    tier = (
        _tier_from_flags(
            critical=flags["critical"],
            warning=flags["warning"],
            watch=flags["watch"],
        )
        if available
        else None
    )
    return _pillar(
        raw={
            "vol_to_liq_ratio": _rounded(ratio, 8),
            "volume_24h_usd": _rounded(volume_24h),
            "volume_m5_usd": _rounded(volume_m5),
            "volume_surge_5m": _rounded(surge, 6),
            "active_pool_count": int(inputs.get("active_pool_count") or 0),
            "pool_count_delta_24h": int(pool_delta),
            "surge_penalty_pts": round(surge_penalty, 4),
            "pool_penalty_pts": round(pool_penalty, 4),
        },
        score=score,
        tier=tier,
        available=available,
        threshold_flags=flags if available else {},
        basis="turnover_ratio_minus_surge_penalty",
    )


def _sell_pressure_pillar(
    inputs: dict[str, Any], snapshot_fresh: bool
) -> dict[str, Any]:
    buys = int(inputs.get("buys_m5") or 0)
    sells = int(inputs.get("sells_m5") or 0)
    buyers = int(inputs.get("buyers_m5") or 0)
    sellers = int(inputs.get("sellers_m5") or 0)
    total = buys + sells
    available = snapshot_fresh
    observed_ratio = sells / total if total > 0 else 0.5
    # Low-trade-count windows are dominated by a couple of routine swaps; blend
    # toward neutral so USDe-style thin 5m flow does not emit false sell flags.
    low_sample = total < 10
    ratio = (
        0.5 + (observed_ratio - 0.5) * (total / 10.0)
        if low_sample
        else observed_ratio
    )
    if ratio < 0.40:
        base = 100.0 - (0.40 - ratio) / 0.40 * 10.0
    elif ratio <= 0.60:
        base = 100.0 - abs(ratio - 0.5) / 0.10 * 15.0
    elif ratio <= 0.65:
        base = 84.0 - (ratio - 0.60) / 0.05 * 9.0
    elif ratio <= 0.75:
        base = 74.0 - (ratio - 0.65) / 0.10 * 24.0
    else:
        base = max(0.0, 49.0 - (ratio - 0.75) * 196.0)

    volume_24h = _number(inputs.get("volume_24h_usd"))
    volume_m5 = _number(inputs.get("volume_m5_usd"))
    surge = (
        volume_m5 / max(volume_24h / 288.0, 1.0)
        if volume_24h is not None and volume_m5 is not None and volume_24h >= 0
        else None
    )
    price_change_m5 = _number(inputs.get("price_change_m5_pct"))
    coordinated = (
        surge is not None
        and surge > 3.0
        and price_change_m5 is not None
        and price_change_m5 < -0.5
    )
    score = _clamp(min(base, 45.0) if coordinated else base) if available else None
    unique_seller_ratio = sellers / max(buyers, 1) if total > 0 else None
    flags = {
        "watch": ratio >= 0.60,
        "warning": ratio >= 0.65,
        "critical": ratio > 0.75 or coordinated,
    }
    if low_sample and sells < 10:
        # Thin windows never escalate; keep the tier Normal until enough sells
        # are observed to make the imbalance meaningful.
        flags = {"watch": False, "warning": False, "critical": False}
    tier = (
        _tier_from_flags(
            critical=flags["critical"],
            warning=flags["warning"],
            watch=flags["watch"],
        )
        if available
        else None
    )
    return _pillar(
        raw={
            "sell_pressure_ratio": _rounded(observed_ratio, 6),
            "unique_seller_ratio": _rounded(unique_seller_ratio, 6),
            "buys_m5": buys,
            "sells_m5": sells,
            "buyers_m5": buyers,
            "sellers_m5": sellers,
            "price_change_m5_pct": _rounded(price_change_m5, 6),
            "volume_surge_5m": _rounded(surge, 6),
            "coordinated_sell": bool(coordinated),
        },
        score=score,
        tier=tier,
        available=available,
        threshold_flags=flags if available else {},
        basis="neutral_default_no_trades" if total == 0 else "five_minute_order_flow",
    )


def _holder_risk_pillar(
    inputs: dict[str, Any], snapshot_fresh: bool
) -> dict[str, Any]:
    share = _number(inputs.get("non_exchange_top10_pct"))
    available = snapshot_fresh and share is not None and 0 <= share <= 100
    if share is None:
        base = None
    else:
        base = _linear(share, HOLDER_CONCENTRATION_ANCHORS)
    churn = _number(inputs.get("holder_churn_24h_pct"))
    churn = 0.0 if churn is None else churn
    penalty = min(15.0, max(0.0, churn - 2.0) * 2.0)
    score = _clamp(base - penalty) if base is not None and available else None
    flags = {
        "watch": score is not None and score < 90.0,
        "warning": score is not None and score < 78.0,
        "critical": False,
    }
    tier = (
        _tier_from_flags(
            critical=flags["critical"],
            warning=flags["warning"],
            watch=flags["watch"],
        )
        if available
        else None
    )
    return _pillar(
        raw={
            "non_exchange_top10_pct": _rounded(share, 6),
            "exchange_share_pct": _rounded(inputs.get("exchange_share_pct"), 6),
            "holder_churn_24h_pct": _rounded(churn, 6),
            "churn_penalty_pts": round(penalty, 4),
        },
        score=score,
        tier=tier,
        available=available,
        threshold_flags=flags if available else {},
        basis="non_exchange_concentration_minus_churn",
    )


def _cross_pool_spread_pillar(
    inputs: dict[str, Any], snapshot_fresh: bool
) -> dict[str, Any]:
    dispersion = _number(inputs.get("dispersion_bps"))
    pool_count = int(inputs.get("active_pool_count") or 0)
    within_share = _number(inputs.get("pool_prices_within_15bps_pct"))
    if dispersion is None:
        base = 100.0 if snapshot_fresh and pool_count >= 1 else None
        dispersion = 0.0
    else:
        base = _linear(dispersion, SPREAD_ANCHORS)
    glitch = (
        dispersion > 10.0 and within_share is not None and within_share >= 0.8
    )
    score = (
        _clamp(max(base, 85.0) if glitch else base)
        if base is not None and snapshot_fresh
        else None
    )
    flags = {
        "watch": dispersion > 10.0 and not glitch,
        "warning": dispersion > 25.0 and not glitch,
        "critical": dispersion > 50.0 and not glitch,
    }
    tier = (
        _tier_from_flags(
            critical=flags["critical"],
            warning=flags["warning"],
            watch=flags["watch"],
        )
        if score is not None
        else None
    )
    return _pillar(
        raw={
            "dispersion_bps": _rounded(dispersion, 6),
            "pool_count": pool_count,
            "pool_prices_within_15bps_pct": _rounded(within_share, 6),
            "single_pool_glitch": bool(glitch),
        },
        score=score,
        tier=tier,
        available=score is not None,
        threshold_flags=flags if score is not None else {},
        basis="single_pool_glitch_filtered" if glitch else "pool_price_dispersion",
    )


def _money(value: float | None) -> str:
    if value is None:
        return "n/a"
    if value >= 1_000_000:
        return f"${value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"${value / 1_000:.0f}K"
    return f"${value:.0f}"


def _weakest_pillar_guardrail(
    pillars: dict[str, dict[str, Any]]
) -> tuple[str, str]:
    """Name the lowest-scoring available pillar so the Warning cap is actionable."""
    weakest_name: str | None = None
    weakest_score: float | None = None
    for name in SIGNAL_ORDER:
        score = _number(pillars.get(name, {}).get("score"))
        if score is None:
            continue
        if weakest_score is None or score < weakest_score:
            weakest_name, weakest_score = name, score
    if weakest_name is None:
        return "Thin Exit Depth", "Cap Supply"
    return WARNING_GUARDRAILS[weakest_name]


def build_protocol_parameters(
    *, status: str, pillars: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """Derive deterministic institutional LTV / threshold / supply-cap guardrails."""
    exit_raw = pillars["exit_depth"].get("raw", {})
    depth_2 = _number(exit_raw.get("exit_depth_2pct_usd"))
    slippage_10m = _number(exit_raw.get("slippage_10m_pct"))
    sell_ratio = _number(
        pillars["sell_pressure"].get("raw", {}).get("sell_pressure_ratio")
    )

    if status == "Unknown":
        return {
            "risk_tier": "Unknown",
            "status": "Unknown",
            "suggested_max_ltv_pct": None,
            "suggested_liquidation_threshold_pct": None,
            "recommended_supply_cap_usd": None,
            "slippage_10m_pct": slippage_10m,
            "guardrail_action": "Pause Pending Evidence",
            "economic_vector": (
                "Required CoinGecko price evidence is missing or stale; no lending "
                "parameter is recommended until the observation is current."
            ),
            "immediate_escalation": False,
        }

    ltv, threshold, multiplier = TIER_PARAMETERS[status]
    cap = round((depth_2 or 0.0) * multiplier, 2)
    if status == "Critical":
        guardrail_action = "Pause Borrows — Freeze Cap"
    elif status == "Warning":
        issue, action = _weakest_pillar_guardrail(pillars)
        guardrail_action = f"{issue} — {action} ({_money(cap)})"
    elif status == "Watch":
        guardrail_action = f"Monitor — Trim Max LTV ({_money(cap)})"
    else:
        guardrail_action = f"Normal LTV & Cap ({_money(cap)})"
    vectors = {
        "Normal": (
            "Peg persistence, exit depth, turnover, order flow, holder concentration, "
            "and cross-pool spread are within institutional tolerances."
        ),
        "Watch": (
            "Watch-level drift: trim max LTV and size the market against divisible "
            "exit depth while monitoring the breached pillar."
        ),
        "Warning": (
            "Elevated stress: halve the supply cap and lower max LTV until peg, depth, "
            "and order flow recover."
        ),
        "Critical": (
            "Critical peg-health: pause new borrows, freeze supply, and review "
            "liquidation incentives against realized exit depth."
        ),
    }
    return {
        "risk_tier": status,
        "status": status,
        "suggested_max_ltv_pct": ltv,
        "suggested_liquidation_threshold_pct": threshold,
        "recommended_supply_cap_usd": cap,
        "slippage_10m_pct": slippage_10m,
        "guardrail_action": guardrail_action,
        "economic_vector": vectors[status],
        "immediate_escalation": bool(
            status == "Critical" and sell_ratio is not None and sell_ratio > 0.75
        ),
    }


def _evidence(name: str, raw: dict[str, Any]) -> list[str]:
    if name == "peg_stability":
        dev = _number(raw.get("peg_dev_bps"))
        persistence = _number(raw.get("persistence_1h"))
        items = []
        if dev is not None:
            items.append(f"Peg deviation {dev:.2f} bps from $1.00.")
        if persistence is not None:
            items.append(f"{persistence * 100:.0f}% of the last hour breached 50 bps.")
        recovery = raw.get("recovery_minutes")
        if recovery is not None:
            items.append(f"Recovery {recovery} minute(s) after the worst breach.")
        return items
    if name == "exit_depth":
        depth = _number(raw.get("exit_depth_2pct_usd"))
        slip = _number(raw.get("slippage_10m_pct"))
        items = []
        if depth is not None:
            items.append(f"2% exit depth {_money(depth)} across verified stable pools.")
        if slip is not None:
            items.append(f"$10,000,000 exit slippage {slip:.2f}%.")
        return items
    if name == "liquidity_health":
        ratio = _number(raw.get("vol_to_liq_ratio"))
        surge = _number(raw.get("volume_surge_5m"))
        items = []
        if ratio is not None:
            items.append(f"24h volume / liquidity {ratio:.3f}.")
        if surge is not None:
            items.append(f"5m volume surge {surge:.2f}x the rolling average.")
        return items
    if name == "sell_pressure":
        ratio = _number(raw.get("sell_pressure_ratio"))
        return (
            [f"5m sell share {ratio * 100:.1f}% of trades."]
            if ratio is not None
            else []
        )
    if name == "holder_risk":
        share = _number(raw.get("non_exchange_top10_pct"))
        exchange = _number(raw.get("exchange_share_pct"))
        items = []
        if share is not None:
            items.append(f"Non-exchange top-10 share {share:.2f}%.")
        if exchange is not None:
            items.append(f"Exchange/protocol top-20 share {exchange:.2f}%.")
        return items
    dispersion = _number(raw.get("dispersion_bps"))
    return (
        [f"Cross-pool price dispersion {dispersion:.2f} bps."]
        if dispersion is not None
        else []
    )


def _risk_vectors(
    *, status: str, pillars: dict[str, dict[str, Any]], parameters: dict[str, Any]
) -> dict[str, Any]:
    vectors = []
    for name in SIGNAL_ORDER:
        pillar = pillars[name]
        tier = pillar.get("tier")
        state = (
            "elevated"
            if tier in {"Watch", "Warning", "Critical"}
            else "clear"
            if pillar.get("available")
            else "unknown"
        )
        vectors.append(
            {
                "id": name,
                "label": PILLAR_LABELS[name],
                "state": state,
                "summary": (
                    f"Pillar score {pillar['score']:.1f}/100."
                    if pillar.get("score") is not None
                    else "Pillar evidence unavailable."
                ),
                "evidence": _evidence(name, pillar.get("raw", {})),
                "recommended_guardrails": {
                    "lending_protocols": parameters["guardrail_action"],
                    "issuers": parameters["economic_vector"],
                },
            }
        )
    return {
        "summary_label": parameters["guardrail_action"],
        "parameters": parameters,
        "vectors": vectors,
        "disclaimer": DISCLAIMER,
        "unknown_policy": (
            "Missing or stale evidence yields Unknown and is never treated as healthy."
        ),
    }


def apply_hysteresis(
    status: str,
    *,
    previous_status: str | None,
    previous_age_seconds: float | None,
    recovery_count: int,
    score: float | None,
) -> tuple[str, dict[str, Any]]:
    """Hold a downgrade for two clean readings; never hold a healthy 90+ score."""
    if status == "Unknown" or previous_status not in {"Warning", "Critical"}:
        return status, {"held": False, "recovery_count": 0}
    if STATUS_RANK[status] >= STATUS_RANK[previous_status]:
        return status, {"held": False, "recovery_count": 0}
    if (
        previous_age_seconds is not None
        and previous_age_seconds > FRESHNESS_LIMIT.total_seconds()
    ):
        return status, {
            "held": False,
            "recovery_count": 0,
            "released_reason": "stale_prior",
        }
    if score is not None and score >= 90.0:
        return status, {
            "held": False,
            "recovery_count": 0,
            "released_reason": "score_above_90",
        }
    next_count = recovery_count + 1
    if next_count >= 2:
        return status, {
            "held": False,
            "recovery_count": 0,
            "released_reason": "recovery_confirmed",
        }
    return previous_status, {
        "held": True,
        "recovery_count": next_count,
        "held_from": previous_status,
        "observed_status": status,
    }


def score_snapshot(
    inputs: dict[str, Any],
    *,
    now: datetime | None = None,
    previous: dict[str, Any] | None = None,
    asset_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Score one observation with the six-pillar v2.0 institutional model."""
    metadata = asset_meta if isinstance(asset_meta, dict) else {}
    observed_at = inputs.get("captured_at")
    now = now or datetime.now(timezone.utc)
    current_time = now if now.tzinfo else now.replace(tzinfo=timezone.utc)

    freshness_seconds: float | None = None
    timestamp_valid = isinstance(observed_at, datetime)
    if timestamp_valid:
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=timezone.utc)
        age_seconds = (current_time - observed_at).total_seconds()
        timestamp_valid = age_seconds >= -CLOCK_SKEW_TOLERANCE_SEC
        if timestamp_valid:
            freshness_seconds = max(0.0, age_seconds)
    snapshot_fresh = (
        timestamp_valid
        and freshness_seconds is not None
        and freshness_seconds <= FRESHNESS_LIMIT.total_seconds()
    )

    pool_prices = inputs.get("pool_prices")
    weighted_median = (
        _weighted_median_price(pool_prices) if isinstance(pool_prices, list) else None
    )
    fallback_price = _number(inputs.get("dex_price_usd"))
    dex_price = fallback_price if fallback_price is not None else weighted_median
    if dex_price is not None:
        inputs = {**inputs, "dex_price_usd": dex_price}

    pillars = {
        "peg_stability": _peg_pillar(inputs, dex_price, snapshot_fresh),
        "exit_depth": _exit_depth_pillar(inputs, snapshot_fresh),
        "liquidity_health": _liquidity_health_pillar(inputs, snapshot_fresh),
        "sell_pressure": _sell_pressure_pillar(inputs, snapshot_fresh),
        "holder_risk": _holder_risk_pillar(inputs, snapshot_fresh),
        "cross_pool_spread": _cross_pool_spread_pillar(inputs, snapshot_fresh),
    }

    core_available = pillars["peg_stability"]["available"]
    available_weight = sum(
        WEIGHTS[name] for name, pillar in pillars.items() if pillar["available"]
    )
    score: float | None = None
    if core_available and available_weight > 0:
        score = round(
            sum(
                WEIGHTS[name] * pillar["score"]
                for name, pillar in pillars.items()
                if pillar["available"] and pillar["score"] is not None
            )
            / available_weight,
            1,
        )
    for name, pillar in pillars.items():
        pillar["base_weight_pct"] = WEIGHTS[name]
        pillar["effective_weight_pct"] = (
            round(WEIGHTS[name] / available_weight * 100, 4)
            if available_weight > 0 and pillar["available"]
            else 0.0
        )

    if score is None:
        status = "Unknown"
    elif score >= 90:
        status = "Normal"
    elif score >= 75:
        status = "Watch"
    elif score >= 50:
        status = "Warning"
    else:
        status = "Critical"

    # A critical peg breach is never masked by strong depth or turnover.
    if (
        status != "Unknown"
        and pillars["peg_stability"]["available"]
        and pillars["peg_stability"]["tier"] == "Critical"
    ):
        status = "Critical"

    previous_status = None
    previous_age = None
    recovery_count = 0
    if previous and isinstance(previous.get("signal_scores_json"), dict):
        prior = previous["signal_scores_json"]
        previous_status = prior.get("status") or previous.get("status")
        recovery_count = int(
            (prior.get("hysteresis") or {}).get("recovery_count", 0) or 0
        )
        prior_captured = previous.get("captured_at")
        if isinstance(prior_captured, datetime):
            if prior_captured.tzinfo is None:
                prior_captured = prior_captured.replace(tzinfo=timezone.utc)
            previous_age = (current_time - prior_captured).total_seconds()
    status, hysteresis = apply_hysteresis(
        status,
        previous_status=previous_status,
        previous_age_seconds=previous_age,
        recovery_count=recovery_count,
        score=score,
    )

    parameters = build_protocol_parameters(status=status, pillars=pillars)
    guidance = _risk_vectors(status=status, pillars=pillars, parameters=parameters)

    available_signal_count = sum(1 for p in pillars.values() if p["available"])
    breached_signal_count = sum(
        1
        for p in pillars.values()
        if p["available"] and p["tier"] not in {None, "Normal"}
    )

    return {
        "peg_health_score": score if status != "Unknown" else None,
        "status": status,
        "worst_pool_zscore": None,
        "signal_scores_json": {
            "methodology_version": METHODOLOGY_VERSION,
            "score": score if status != "Unknown" else None,
            "status": status,
            "asset": metadata.get("symbol"),
            "available_weight_pct": round(available_weight, 4),
            "available_signal_count": available_signal_count,
            "breached_signal_count": breached_signal_count,
            "signals": pillars,
            "pillars": pillars,
            "protocol_parameters": parameters,
            "protocol_risk_guidance": guidance,
            "freshness": {
                "snapshot_age_sec": (
                    round(freshness_seconds, 2)
                    if freshness_seconds is not None
                    else None
                ),
                "snapshot": "fresh" if snapshot_fresh else "stale",
                "max_age_sec": FRESHNESS_LIMIT.total_seconds(),
            },
            "hysteresis": hysteresis,
        },
    }
