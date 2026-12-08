"""Versioned Peg-Health scoring and recovery hysteresis rules."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

METHODOLOGY_VERSION = "1.1"
FRESHNESS_LIMIT = timedelta(minutes=20)
MIN_SCORING_POOL_LIQUIDITY_USD = 100_000.0
WEIGHTS = {
    "price_deviation": 35.0,
    "pool_skew": 25.0,
    "liquidity_drop": 15.0,
    "oracle_health": 15.0,
    "holder_concentration": 10.0,
}
SIGNAL_ORDER = tuple(WEIGHTS)
STATUS_RANK = {"Unknown": -1, "Normal": 0, "Watch": 1, "Warning": 2, "Critical": 3}


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _linear(value: float, anchors: list[tuple[float, float]]) -> float:
    if value <= anchors[0][0]:
        return anchors[0][1]
    for (x0, y0), (x1, y1) in zip(anchors, anchors[1:]):
        if value <= x1:
            return y0 + (value - x0) * (y1 - y0) / (x1 - x0)
    return anchors[-1][1]


def _signal(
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
        "score": round(max(0.0, min(100.0, score)), 2) if score is not None else None,
        "tier": tier,
        **metadata,
    }


def _tier_from_flags(*, critical: bool, warning: bool, watch: bool) -> str:
    if critical:
        return "Critical"
    if warning:
        return "Warning"
    if watch:
        return "Watch"
    return "Normal"


def _pool_signal(
    inputs: dict[str, Any],
) -> tuple[dict[str, Any], float | None]:
    current_pools = inputs.get("pool_observations")
    all_stable_rows = [
        row
        for row in current_pools
        if isinstance(row, dict)
        and row.get("stable_pair_eligible") is True
        and _number(row.get("dominance_pct")) is not None
        and 0 <= float(row["dominance_pct"]) <= 100
    ] if isinstance(current_pools, list) else []
    canary_rows = [
        row
        for row in all_stable_rows
        if (_number(row.get("liquidity_usd")) or 0) < MIN_SCORING_POOL_LIQUIDITY_USD
    ]
    pool_rows = [
        row
        for row in all_stable_rows
        if (_number(row.get("liquidity_usd")) or 0) >= MIN_SCORING_POOL_LIQUIDITY_USD
        and (_number(row.get("liquidity_usd")) or 0) > 0
    ]
    dominance = _number(inputs.get("worst_pool_dominance_pct"))
    if dominance is None and pool_rows:
        total_liquidity = sum(float(row["liquidity_usd"]) for row in pool_rows)
        dominance = (
            sum(
                float(row["dominance_pct"]) * float(row["liquidity_usd"])
                for row in pool_rows
            )
            / total_liquidity
            if total_liquidity > 0
            else None
        )
    if dominance is None or not 0 <= dominance <= 100 or not pool_rows:
        return (
            _signal(
                raw={
                    "liquidity_weighted_stable_pair_dominance_pct": dominance,
                    "zscore": None,
                    "canary_pools": [
                        {
                            "pool_id": row.get("pool_id"),
                            "dominance_pct": _number(row.get("dominance_pct")),
                            "liquidity_usd": _number(row.get("liquidity_usd")),
                        }
                        for row in canary_rows
                    ],
                },
                score=None,
                tier=None,
                available=False,
                zscore=None,
                bootstrap_mode=True,
                threshold_flags={},
                basis="no_verified_stable_pool_at_minimum_liquidity",
            ),
            None,
        )

    history_by_pool = inputs.get("pool_history", {})
    pool_zscores: list[tuple[float, dict[str, Any]]] = []
    for row in pool_rows:
        pool_id = row.get("pool_id")
        history = (
            history_by_pool.get(pool_id, [])
            if pool_id is not None and isinstance(history_by_pool, dict)
            else []
        )
        valid = []
        for item in history:
            if isinstance(item, dict):
                observed = _number(item.get("dominance_pct"))
                timestamp = item.get("captured_at")
            elif isinstance(item, (list, tuple)) and len(item) == 2:
                timestamp, raw_value = item
                observed = _number(raw_value)
            else:
                continue
            if (
                observed is not None
                and 0 <= observed <= 100
                and isinstance(timestamp, datetime)
            ):
                valid.append((timestamp, observed))
        valid.sort(key=lambda pair: pair[0])
        if (
            len(valid) >= 24
            and valid[-1][0] - valid[0][0] >= timedelta(hours=24)
        ):
            values = [value for _, value in valid]
            mean = sum(values) / len(values)
            variance = sum((value - mean) ** 2 for value in values) / (len(values) - 1)
            deviation = math.sqrt(variance)
            if deviation > 0:
                pool_zscores.append(
                    (
                        (float(row["dominance_pct"]) - mean) / deviation,
                        row,
                    )
                )

    zscore = _number(inputs.get("worst_pool_zscore"))
    if zscore is None and pool_zscores:
        zscore, selected = max(pool_zscores, key=lambda pair: pair[0])
    else:
        selected = max(
            pool_rows,
            key=lambda row: float(row["dominance_pct"]),
        )
    selected_pool_id = selected.get("pool_id")
    if zscore is None and selected_pool_id is not None and not pool_zscores:
        zscore = None
    bootstrap_mode = zscore is None
    dominance_score = _linear(
        dominance,
        [(0.0, 100.0), (60.0, 100.0), (75.0, 60.0), (85.0, 0.0), (100.0, 0.0)],
    )
    z_score = (
        _linear(zscore, [(-100.0, 100.0), (1.0, 100.0), (2.0, 75.0), (3.0, 50.0), (4.0, 0.0)])
        if zscore is not None
        else None
    )
    score = dominance_score if bootstrap_mode else min(dominance_score, z_score)
    flags = {
        "watch": zscore is not None and zscore >= 2.0,
        "warning": dominance >= 75.0 or (zscore is not None and zscore >= 3.0),
        "critical": dominance >= 85.0 or (zscore is not None and zscore >= 4.0),
    }
    raw_tier = _tier_from_flags(
        critical=flags["critical"],
        warning=flags["warning"],
        watch=flags["watch"],
    )
    if bootstrap_mode:
        tier = (
            "Watch"
            if STATUS_RANK[raw_tier] > STATUS_RANK["Watch"]
            else raw_tier
        )
    elif zscore is not None and zscore >= 3.0:
        tier = (
            "Warning"
            if STATUS_RANK[raw_tier] > STATUS_RANK["Warning"]
            else raw_tier
        )
    else:
        tier = (
            "Watch"
            if STATUS_RANK[raw_tier] > STATUS_RANK["Watch"]
            else raw_tier
        )
    return (
        _signal(
            raw={
                "liquidity_weighted_stable_pair_dominance_pct": dominance,
                "zscore": zscore,
                "selected_pool_id": selected_pool_id,
                "selected_pool_dominance_pct": _number(
                    selected.get("dominance_pct")
                ),
                "scoring_pool_count": len(pool_rows),
                "scoring_liquidity_usd": sum(
                    float(row["liquidity_usd"]) for row in pool_rows
                ),
                "canary_pools": [
                    {
                        "pool_id": row.get("pool_id"),
                        "dominance_pct": _number(row.get("dominance_pct")),
                        "liquidity_usd": _number(row.get("liquidity_usd")),
                    }
                    for row in canary_rows
                ],
            },
            score=score,
            tier=tier,
            available=True,
            zscore=zscore,
            bootstrap_mode=bootstrap_mode,
            threshold_flags=flags,
            observed_tier=raw_tier,
            basis="absolute_dominance_only" if bootstrap_mode else "zscore_and_dominance",
        ),
        zscore,
    )


def score_snapshot(
    inputs: dict[str, Any],
    *,
    now: datetime | None = None,
    previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Score one observation; core price/pool gaps and stale snapshots yield Unknown."""
    observed_at = inputs.get("captured_at")
    now = now or datetime.now(timezone.utc)
    if not isinstance(observed_at, datetime):
        observed_at = now
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=timezone.utc)
    current_time = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    freshness_seconds = max(0.0, (current_time - observed_at).total_seconds())
    snapshot_fresh = freshness_seconds <= FRESHNESS_LIMIT.total_seconds()

    dex_price = _number(inputs.get("dex_price_usd"))
    deviation = (
        round(abs(dex_price - 1.0) * 100, 10)
        if dex_price is not None
        else None
    )
    price_available = snapshot_fresh and dex_price is not None and dex_price > 0
    price_score = (
        _linear(deviation, [(0.0, 100.0), (0.1, 90.0), (0.3, 75.0), (0.75, 50.0), (1.5, 0.0)])
        if price_available and deviation is not None
        else None
    )
    price_flags = {
        "watch": deviation is not None and deviation >= 0.30,
        "warning": deviation is not None and deviation >= 0.75,
        "critical": deviation is not None and deviation >= 1.50,
    }
    price_signal = _signal(
        raw={"dex_price_usd": dex_price, "deviation_pct": deviation},
        score=price_score,
        tier=(
            _tier_from_flags(
                critical=price_flags["critical"],
                warning=price_flags["warning"],
                watch=price_flags["watch"],
            )
            if price_available
            else None
        ),
        available=price_available,
        threshold_flags=price_flags if price_available else {},
        freshness="fresh" if snapshot_fresh else "stale",
    )

    pool_signal, pool_zscore = _pool_signal(inputs)
    pool_signal["available"] = bool(pool_signal["available"] and snapshot_fresh)
    if not snapshot_fresh:
        pool_signal["score"] = None
        pool_signal["tier"] = None
        pool_signal["freshness"] = "stale"
    else:
        pool_signal["freshness"] = "fresh"

    liquidity_change = _number(inputs.get("liquidity_24h_change_pct"))
    liquidity_available = snapshot_fresh and liquidity_change is not None
    liquidity_score = (
        _linear(
            liquidity_change,
            [(-100.0, 0.0), (-50.0, 0.0), (-35.0, 50.0), (-20.0, 75.0), (0.0, 100.0), (100.0, 100.0)],
        )
        if liquidity_available and liquidity_change is not None
        else None
    )
    liquidity_flags = {
        "watch": liquidity_change is not None and liquidity_change <= -20.0,
        "warning": liquidity_change is not None and liquidity_change <= -35.0,
        "critical": liquidity_change is not None and liquidity_change <= -50.0,
    }
    liquidity_signal = _signal(
        raw={"change_24h_pct": liquidity_change},
        score=liquidity_score,
        tier=(
            _tier_from_flags(
                critical=liquidity_flags["critical"],
                warning=liquidity_flags["warning"],
                watch=liquidity_flags["watch"],
            )
            if liquidity_available
            else None
        ),
        available=liquidity_available,
        threshold_flags=liquidity_flags if liquidity_available else {},
    )

    spread = _number(inputs.get("dex_oracle_spread_pct"))
    oracle_age = _number(inputs.get("oracle_age_sec"))
    heartbeat = _number(inputs.get("oracle_heartbeat_sec"))
    max_oracle_age = min(60.0, 2 * heartbeat) if heartbeat and heartbeat > 0 else 60.0
    oracle_fresh = oracle_age is None or oracle_age <= max_oracle_age
    spread_available = spread is not None and spread >= 0
    age_available = oracle_age is not None and heartbeat is not None and heartbeat > 0
    if spread_available:
        spread_score = _linear(
            spread,
            [(0.0, 100.0), (0.1, 100.0), (0.25, 75.0), (0.5, 50.0), (1.0, 0.0)],
        )
    else:
        spread_score = None
    age_ratio = oracle_age / heartbeat if age_available and heartbeat else None
    age_score = (
        _linear(age_ratio, [(0.0, 100.0), (1.0, 100.0), (2.0, 75.0), (4.0, 0.0)])
        if age_ratio is not None
        else None
    )
    oracle_dimensions = [
        value
        for value in (spread_score, age_score)
        if value is not None
    ]
    oracle_available = snapshot_fresh and oracle_fresh and bool(oracle_dimensions)
    oracle_score = min(oracle_dimensions) if oracle_available else None
    oracle_flags = {
        "watch": (
            (age_ratio is not None and age_ratio >= 2.0)
            or (spread is not None and spread >= 0.25)
        ),
        "warning": spread is not None and spread >= 0.50,
        "critical": spread is not None and spread >= 1.00,
    }
    oracle_signal = _signal(
        raw={
            "spread_pct": spread,
            "age_sec": oracle_age,
            "heartbeat_sec": heartbeat,
            "age_ratio": age_ratio,
        },
        score=oracle_score,
        tier=(
            _tier_from_flags(
                critical=oracle_flags["critical"],
                warning=oracle_flags["warning"],
                watch=oracle_flags["watch"],
            )
            if oracle_available
            else None
        ),
        available=oracle_available,
        threshold_flags=oracle_flags if oracle_available else {},
        basis=(
            "spread_and_age"
            if spread_score is not None and age_score is not None
            else "spread_only"
            if spread_score is not None
            else "age_only"
            if age_score is not None
            else "unavailable"
        ),
        freshness="stale" if not oracle_fresh else "fresh",
    )

    holder_delta = _number(inputs.get("top10_holder_delta_pts"))
    holder_share = _number(inputs.get("top10_holder_share_pct"))
    holder_available = (
        snapshot_fresh
        and holder_share is not None
        and 0 <= holder_share <= 100
        and holder_delta is not None
    )
    holder_score = (
        _linear(holder_delta, [(-100.0, 100.0), (0.0, 100.0), (5.0, 75.0), (10.0, 0.0)])
        if holder_available and holder_delta is not None
        else None
    )
    holder_flags = {
        "watch": holder_delta is not None and holder_delta > 0,
        "warning": holder_delta is not None and holder_delta >= 5.0,
        "critical": holder_delta is not None and holder_delta >= 10.0,
    }
    holder_signal = _signal(
        raw={"top10_share_pct": holder_share, "delta_pts": holder_delta},
        score=holder_score,
        tier=(
            _tier_from_flags(
                critical=holder_flags["critical"],
                warning=holder_flags["warning"],
                watch=holder_flags["watch"],
            )
            if holder_available
            else None
        ),
        available=holder_available,
        threshold_flags=holder_flags if holder_available else {},
    )

    signals = {
        "price_deviation": price_signal,
        "pool_skew": pool_signal,
        "liquidity_drop": liquidity_signal,
        "oracle_health": oracle_signal,
        "holder_concentration": holder_signal,
    }
    core_available = price_signal["available"] and pool_signal["available"]
    available_weight = sum(
        WEIGHTS[name] for name, signal in signals.items() if signal["available"]
    )
    score = None
    if core_available and available_weight > 0:
        score = round(
            sum(
                WEIGHTS[name] * signal["score"]
                for name, signal in signals.items()
                if signal["available"] and signal["score"] is not None
            )
            / available_weight,
            1,
        )
    for name, signal in signals.items():
        signal["base_weight_pct"] = WEIGHTS[name]
        signal["effective_weight_pct"] = (
            round(WEIGHTS[name] / available_weight * 100, 4)
            if available_weight > 0 and signal["available"]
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
    if status != "Unknown":
        price_critical = price_signal["available"] and price_signal["tier"] == "Critical"
        oracle_critical = oracle_signal["available"] and oracle_signal["tier"] == "Critical"
        most_severe = max(
            (
                "Warning"
                if signal["tier"] == "Critical"
                and name not in {"price_deviation", "oracle_health"}
                else signal["tier"]
                for name, signal in signals.items()
                if signal["available"]
            ),
            key=lambda tier: STATUS_RANK[tier],
            default="Normal",
        )
        if STATUS_RANK[most_severe] > STATUS_RANK[status]:
            status = most_severe
        if price_critical or oracle_critical:
            status = "Critical"

        non_pool_elevated = any(
            signal["available"] and signal["tier"] not in {None, "Normal"}
            for name, signal in signals.items()
            if name != "pool_skew"
        )
        deviation_is_healthy = deviation is not None and deviation < 0.25
        if (
            pool_signal["available"]
            and pool_signal["tier"] not in {None, "Normal"}
            and not non_pool_elevated
            and deviation_is_healthy
        ):
            pool_limit = (
                "Watch"
                if pool_signal["bootstrap_mode"]
                or (_number(pool_signal.get("zscore")) or 0) < 3.0
                else "Warning"
            )
            if STATUS_RANK[status] > STATUS_RANK[pool_limit]:
                status = pool_limit

        if (
            status == "Critical"
            and pool_signal["available"]
            and pool_signal["tier"] not in {None, "Normal"}
            and not price_critical
            and not oracle_critical
        ):
            non_pool_weight = sum(
                WEIGHTS[name]
                for name, signal in signals.items()
                if name != "pool_skew" and signal["available"]
            )
            non_pool_score = (
                sum(
                    WEIGHTS[name] * signal["score"]
                    for name, signal in signals.items()
                    if name != "pool_skew"
                    and signal["available"]
                    and signal["score"] is not None
                )
                / non_pool_weight
                if non_pool_weight > 0
                else None
            )
            if non_pool_score is None or non_pool_score >= 50:
                status = "Warning"

    recovery_count = 0
    if previous and isinstance(previous.get("signal_scores_json"), dict):
        recovery_count = int(
            previous["signal_scores_json"].get("hysteresis", {}).get(
                "recovery_count", 0
            )
            or 0
        )
    status, hysteresis = apply_hysteresis(
        status,
        signals,
        previous,
        recovery_count=recovery_count,
    )
    available_signal_count = sum(
        signal["available"] for signal in signals.values()
    )
    breached_signal_count = sum(
        signal["available"] and signal["tier"] not in {None, "Normal"}
        for signal in signals.values()
    )
    return {
        "peg_health_score": score if status != "Unknown" else None,
        "status": status,
        "worst_pool_zscore": pool_zscore,
        "signal_scores_json": {
            "methodology_version": METHODOLOGY_VERSION,
            "score": score if status != "Unknown" else None,
            "status": status,
            "available_weight_pct": round(available_weight, 4),
            "available_signal_count": available_signal_count,
            "breached_signal_count": breached_signal_count,
            "signals": signals,
            "freshness": {
                "snapshot_age_sec": round(freshness_seconds, 2),
                "snapshot": "fresh" if snapshot_fresh else "stale",
                "max_age_sec": FRESHNESS_LIMIT.total_seconds(),
            },
            "hysteresis": hysteresis,
        },
    }


def _recovery_cleared(
    signal_name: str,
    prior_signal: dict[str, Any],
    current_signal: dict[str, Any],
) -> bool:
    if not current_signal.get("available"):
        return False
    prior_tier = prior_signal.get("tier")
    raw = current_signal.get("raw", {})
    if signal_name == "price_deviation":
        deviation = _number(raw.get("deviation_pct"))
        limit = {"Watch": 0.24, "Warning": 0.60, "Critical": 1.20}.get(prior_tier)
        return deviation is not None and limit is not None and deviation < limit
    if signal_name == "pool_skew":
        dominance = _number(raw.get("worst_pool_dominance_pct"))
        zscore = _number(raw.get("zscore"))
        prior_zscore = _number(prior_signal.get("raw", {}).get("zscore"))
        if prior_zscore is not None and zscore is None:
            return False
        if prior_tier == "Critical":
            return dominance is not None and dominance < 80 and (
                zscore is None or zscore < 3.5
            )
        if prior_tier == "Warning":
            return dominance is not None and dominance < 70 and (
                zscore is None or zscore < 2.5
            )
        return dominance is not None and dominance < 70 and (zscore is None or zscore < 1.5)
    if signal_name == "liquidity_drop":
        change = _number(raw.get("change_24h_pct"))
        limit = {"Watch": -15.0, "Warning": -30.0, "Critical": -45.0}.get(prior_tier)
        return change is not None and limit is not None and change > limit
    if signal_name == "oracle_health":
        spread = _number(raw.get("spread_pct"))
        age_ratio = _number(raw.get("age_ratio"))
        if prior_tier == "Critical":
            return spread is not None and spread < 0.90
        if prior_tier == "Warning":
            return spread is not None and spread < 0.40
        prior_raw = prior_signal.get("raw", {})
        prior_spread = _number(prior_raw.get("spread_pct"))
        prior_age_ratio = _number(prior_raw.get("age_ratio"))
        checks = []
        if prior_spread is not None and prior_spread >= 0.25:
            checks.append(spread is not None and spread < 0.15)
        if prior_age_ratio is not None and prior_age_ratio >= 2.0:
            checks.append(age_ratio is not None and age_ratio < 1.5)
        return bool(checks) and all(checks)
    if signal_name == "holder_concentration":
        delta = _number(raw.get("delta_pts"))
        limit = {"Watch": -1.0, "Warning": 4.0, "Critical": 9.0}.get(prior_tier)
        return delta is not None and limit is not None and delta < limit
    return False


def apply_hysteresis(
    candidate_status: str,
    current_signals: dict[str, dict[str, Any]],
    previous: dict[str, Any] | None,
    *,
    recovery_count: int = 0,
) -> tuple[str, dict[str, Any]]:
    if candidate_status == "Unknown" or not previous:
        return candidate_status, {
            "recovery_count": 0,
            "held": False,
            "recovery_ready": False,
        }
    previous_json = previous.get("signal_scores_json")
    previous_version = (
        previous_json.get("methodology_version")
        if isinstance(previous_json, dict)
        else None
    )
    if previous_version and previous_version != METHODOLOGY_VERSION:
        return candidate_status, {
            "recovery_count": 0,
            "held": False,
            "recovery_ready": False,
            "reason": "methodology_version_changed",
        }
    previous_status = previous.get("status")
    if previous_status not in STATUS_RANK or previous_status in {"Unknown", "Normal"}:
        return candidate_status, {
            "recovery_count": 0,
            "held": False,
            "recovery_ready": False,
        }
    if STATUS_RANK[candidate_status] >= STATUS_RANK[previous_status]:
        return candidate_status, {
            "recovery_count": 0,
            "held": False,
            "recovery_ready": False,
        }

    prior_json = previous.get("signal_scores_json")
    prior_signals = prior_json.get("signals", {}) if isinstance(prior_json, dict) else {}
    prior_hysteresis = (
        prior_json.get("hysteresis", {}) if isinstance(prior_json, dict) else {}
    )
    saved_causes = (
        prior_hysteresis.get("causes", [])
        if isinstance(prior_hysteresis, dict)
        else []
    )
    causes = []
    if isinstance(saved_causes, list) and saved_causes:
        for item in saved_causes:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            tier = item.get("tier")
            signal = prior_signals.get(name)
            if isinstance(name, str) and isinstance(signal, dict) and tier in STATUS_RANK:
                causes.append((name, {**signal, "tier": tier}))
    else:
        causes = [
            (name, signal)
            for name, signal in prior_signals.items()
            if isinstance(signal, dict)
            and signal.get("available")
            and STATUS_RANK.get(signal.get("tier"), 0) >= STATUS_RANK[previous_status]
        ]
    if not causes:
        return candidate_status, {
            "recovery_count": 0,
            "held": False,
            "recovery_ready": True,
            "reason": "no_signal_causes_recorded",
        }
    saved_cause_metadata = [
        {"name": name, "tier": signal.get("tier")}
        for name, signal in causes
    ]
    all_recovered = all(
        _recovery_cleared(name, signal, current_signals.get(name, {}))
        for name, signal in causes
    )
    next_count = recovery_count + 1 if all_recovered else 0
    if next_count >= 2:
        return candidate_status, {
            "recovery_count": next_count,
            "held": False,
            "recovery_ready": True,
            "causes": saved_cause_metadata,
        }
    return previous_status, {
        "recovery_count": next_count,
        "held": True,
        "recovery_ready": all_recovered,
        "causes": saved_cause_metadata,
    }
