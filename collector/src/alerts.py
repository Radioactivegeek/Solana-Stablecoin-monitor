"""Persistent Warning/Critical alert evaluation and chat-channel delivery."""

from __future__ import annotations

import argparse
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import httpx
from dotenv import load_dotenv

from db import ROOT, open_connection

ATTRIBUTION = "Data by CoinGecko API"
ALERT_COOLDOWN = timedelta(minutes=60)
STATUS_RANK = {"Unknown": -1, "Normal": 0, "Watch": 1, "Warning": 2, "Critical": 3}
SIGNAL_LABELS = {
    "peg_stability": "Peg stability",
    "exit_depth": "Exit depth",
    "liquidity_health": "Liquidity health",
    "sell_pressure": "Sell pressure",
    "holder_risk": "Holder risk",
    "cross_pool_spread": "Cross-pool spread",
    "liquidity_contraction": "Liquidity contraction",
    "holder_concentration": "Holder concentration",
    "price_deviation": "Price deviation",
    "pool_skew": "Pool skew",
    "liquidity_drop": "Liquidity drop",
    "oracle_health": "Oracle health",
}
logger = logging.getLogger("alerts")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


def build_alert_message(
    *,
    symbol: str,
    status: str,
    score: float | None,
    signals: dict[str, Any],
    dex_price_usd: Any,
    captured_at: datetime,
) -> str:
    signal_names = SIGNAL_LABELS
    active = [
        signal_names.get(name, name)
        for name, signal in signals.items()
        if isinstance(signal, dict)
        and signal.get("available")
        and signal.get("tier") in {"Warning", "Critical"}
    ]
    reason = ", ".join(active) if active else "score/status threshold"
    score_text = f"{score:.1f}/100" if score is not None else "Unknown"
    price_text = f"${float(dex_price_usd):.6f}" if dex_price_usd is not None else "unavailable"
    return (
        f"{symbol} peg-health status: {status}\n"
        f"Score: {score_text}\n"
        f"DEX price: {price_text}\n"
        f"Triggering signals: {reason}\n"
        f"Observed: {captured_at.astimezone(timezone.utc).isoformat()}\n"
        f"Flags observations detected within the polling interval. {ATTRIBUTION}"
    )


def telegram_payload(message: str, chat_id: str) -> dict[str, Any]:
    return {
        "chat_id": chat_id,
        "text": message,
        "disable_web_page_preview": True,
    }


def discord_payload(message: str) -> dict[str, Any]:
    return {"content": message}


def send_telegram(
    message: str,
    *,
    bot_token: str | None = None,
    chat_id: str | None = None,
    client: httpx.Client | None = None,
) -> bool:
    token = (bot_token if bot_token is not None else os.getenv("TELEGRAM_BOT_TOKEN", "")).strip()
    recipient = (chat_id if chat_id is not None else os.getenv("TELEGRAM_CHAT_ID", "")).strip()
    if not token or not recipient:
        return False
    owns_client = client is None
    http = client or httpx.Client(timeout=httpx.Timeout(8.0, connect=4.0))
    try:
        response = http.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json=telegram_payload(message, recipient),
        )
        if response.status_code != 200:
            return False
        try:
            payload = response.json()
        except ValueError:
            return False
        return isinstance(payload, dict) and payload.get("ok") is True
    except httpx.RequestError:
        return False
    finally:
        if owns_client:
            http.close()


def send_discord(
    message: str,
    *,
    webhook_url: str | None = None,
    client: httpx.Client | None = None,
) -> bool:
    webhook = (
        webhook_url
        if webhook_url is not None
        else os.getenv("DISCORD_WEBHOOK_URL", "")
    ).strip()
    if not webhook:
        return False
    owns_client = client is None
    http = client or httpx.Client(timeout=httpx.Timeout(8.0, connect=4.0))
    try:
        response = http.post(webhook, json=discord_payload(message))
        return response.status_code in {200, 204}
    except httpx.RequestError:
        return False
    finally:
        if owns_client:
            http.close()


def consecutive_breach_count(statuses: list[str]) -> int:
    count = 0
    for status in statuses:
        if status not in {"Warning", "Critical"}:
            break
        count += 1
    return count


def should_emit_alert(
    statuses: list[str],
    *,
    latest_alert_severity: str | None,
    cooldown_until: datetime | None,
    now: datetime,
) -> tuple[bool, bool, int]:
    """Return (eligible, escalation_override, consecutive_breaches)."""
    breaches = consecutive_breach_count(statuses)
    if breaches < 2:
        return False, False, breaches
    current = statuses[0]
    severity_rank = STATUS_RANK[current]
    last_rank = STATUS_RANK.get(latest_alert_severity or "", -1)
    escalation = current == "Critical" and latest_alert_severity == "Warning"
    if escalation:
        return True, True, breaches
    if cooldown_until and cooldown_until > now and severity_rank <= last_rank:
        return False, False, breaches
    return True, False, breaches


def _read_current_alert_context(
    connection: Any,
    stablecoin_id: int,
    captured_at: datetime,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT status, captured_at, peg_health_score, signal_scores_json,
                   dex_price_usd
            FROM asset_snapshots
            WHERE stablecoin_id = %s AND captured_at <= %s
            ORDER BY captured_at DESC
            LIMIT 2
            """,
            (stablecoin_id, captured_at),
        )
        snapshots = [
            {
                "status": row[0],
                "captured_at": row[1],
                "peg_health_score": row[2],
                "signal_scores_json": row[3],
                "dex_price_usd": row[4],
            }
            for row in cursor.fetchall()
        ]
        cursor.execute(
            """
            SELECT id, severity, cooldown_until, telegram_delivered,
                   discord_delivered, triggered_at
            FROM alerts
            WHERE stablecoin_id = %s
            ORDER BY triggered_at DESC
            LIMIT 1
            """,
            (stablecoin_id,),
        )
        row = cursor.fetchone()
    latest_alert = None
    if row:
        latest_alert = {
            "id": row[0],
            "severity": row[1],
            "cooldown_until": row[2],
            "telegram_delivered": row[3],
            "discord_delivered": row[4],
            "triggered_at": row[5],
        }
    return snapshots, latest_alert


def process_asset_alert(
    connection: Any,
    *,
    stablecoin_id: int,
    symbol: str,
    snapshot: dict[str, Any],
    now: datetime | None = None,
    telegram_sender: Callable[[str], bool] | None = None,
    discord_sender: Callable[[str], bool] | None = None,
) -> bool:
    """Persist an eligible alert and update channel state without leaking credentials."""
    now = now or datetime.now(timezone.utc)
    current_snapshot = snapshot
    history, latest_alert = _read_current_alert_context(
        connection, stablecoin_id, current_snapshot["captured_at"]
    )
    statuses = [row["status"] for row in history]
    previous_status = history[1]["status"] if len(history) > 1 else None
    should_send, escalation, breaches = should_emit_alert(
        statuses,
        latest_alert_severity=latest_alert["severity"] if latest_alert else None,
        cooldown_until=latest_alert["cooldown_until"] if latest_alert else None,
        now=now,
    )
    parameters = current_snapshot.get("signal_scores_json", {}).get(
        "protocol_parameters", {}
    )
    if (
        isinstance(parameters, dict)
        and parameters.get("immediate_escalation") is True
        and breaches >= 2
    ):
        should_send, escalation = True, True
    if not should_send:
        return False

    telegram_configured = bool(
        os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        and os.getenv("TELEGRAM_CHAT_ID", "").strip()
    )
    discord_configured = bool(os.getenv("DISCORD_WEBHOOK_URL", "").strip())
    signals = current_snapshot.get("signal_scores_json", {}).get("signals", {})
    message = build_alert_message(
        symbol=symbol,
        status=current_snapshot["status"],
        score=current_snapshot.get("peg_health_score"),
        signals=signals,
        dex_price_usd=current_snapshot.get("dex_price_usd"),
        captured_at=current_snapshot["captured_at"],
    )

    same_severity_retry = (
        latest_alert
        and latest_alert["severity"] == current_snapshot["status"]
        and now - latest_alert["triggered_at"] <= ALERT_COOLDOWN
    )
    if same_severity_retry:
        retry_telegram = telegram_configured and not latest_alert["telegram_delivered"]
        retry_discord = discord_configured and not latest_alert["discord_delivered"]
        if not retry_telegram and not retry_discord:
            return False
    if same_severity_retry:
        alert_id = latest_alert["id"]
        telegram_delivered = bool(latest_alert["telegram_delivered"])
        discord_delivered = bool(latest_alert["discord_delivered"])
    else:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO alerts (
                    stablecoin_id, triggered_at, severity, previous_status,
                    new_status, peg_health_score, trigger_reason,
                    consecutive_breaches, telegram_delivered,
                    discord_delivered, cooldown_until
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, FALSE, FALSE, NULL)
                RETURNING id
                """,
                (
                    stablecoin_id,
                    now,
                    current_snapshot["status"],
                    previous_status,
                    current_snapshot["status"],
                    current_snapshot.get("peg_health_score"),
                    ", ".join(
                        SIGNAL_LABELS.get(name, name)
                        for name, signal in signals.items()
                        if isinstance(signal, dict)
                        and signal.get("available")
                        and signal.get("tier") in {"Warning", "Critical"}
                    )
                    or "health score threshold",
                    max(1, breaches),
                ),
            )
            alert_id = cursor.fetchone()[0]
        connection.commit()
        telegram_delivered = False
        discord_delivered = False

    new_delivery = False
    if telegram_configured and not telegram_delivered:
        sender = telegram_sender or (
            lambda text: send_telegram(text)
        )
        telegram_delivered = bool(sender(message))
        new_delivery = new_delivery or telegram_delivered
    if discord_configured and not discord_delivered:
        sender = discord_sender or (
            lambda text: send_discord(text)
        )
        discord_delivered = bool(sender(message))
        new_delivery = new_delivery or discord_delivered

    any_delivered = telegram_delivered or discord_delivered
    cooldown_until = (
        now + ALERT_COOLDOWN
        if new_delivery
        else latest_alert["cooldown_until"]
        if same_severity_retry and any_delivered
        else None
    )
    with connection.cursor() as cursor:
        cursor.execute(
            """
            UPDATE alerts
            SET telegram_delivered = %s,
                discord_delivered = %s,
                cooldown_until = %s
            WHERE id = %s
            """,
            (telegram_delivered, discord_delivered, cooldown_until, alert_id),
        )
    connection.commit()
    logger.info(
        "Alert persisted for %s status=%s escalation=%s telegram=%s discord=%s",
        symbol,
        current_snapshot["status"],
        escalation,
        telegram_delivered,
        discord_delivered,
    )
    return True


def _test_message() -> int:
    load_dotenv(ROOT / ".env", override=False)
    now = datetime.now(timezone.utc)
    message = build_alert_message(
        symbol="TEST",
        status="Warning",
        score=74.0,
        signals={
            "price_deviation": {
                "available": True,
                "tier": "Warning",
            }
        },
        dex_price_usd=0.992,
        captured_at=now,
    )
    telegram_configured = bool(
        os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        and os.getenv("TELEGRAM_CHAT_ID", "").strip()
    )
    discord_configured = bool(os.getenv("DISCORD_WEBHOOK_URL", "").strip())
    telegram_ok = send_telegram(message) if telegram_configured else False
    discord_ok = send_discord(message) if discord_configured else False
    print(
        "test_message "
        f"telegram={'delivered' if telegram_ok else 'not-delivered-or-not-configured'} "
        f"discord={'delivered' if discord_ok else 'not-delivered-or-not-configured'}"
    )
    return 0 if (telegram_ok or discord_ok) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-message", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.test_message:
        return _test_message()
    parser.error("Use --test-message for a standalone delivery check.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
