import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "collector" / "src"))

from alerts import (  # noqa: E402
    build_alert_message,
    consecutive_breach_count,
    discord_payload,
    process_asset_alert,
    send_discord,
    send_telegram,
    should_emit_alert,
    telegram_payload,
)
from db import sanitize_log_endpoint  # noqa: E402


NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def test_one_bad_reading_does_not_alert_and_two_consecutive_do() -> None:
    assert consecutive_breach_count(["Warning"]) == 1
    assert should_emit_alert(
        ["Warning"],
        latest_alert_severity=None,
        cooldown_until=None,
        now=NOW,
    ) == (False, False, 1)
    assert should_emit_alert(
        ["Warning", "Critical"],
        latest_alert_severity=None,
        cooldown_until=None,
        now=NOW,
    ) == (True, False, 2)


def test_unknown_breaks_persistence_and_cooldown_suppresses_repeat() -> None:
    assert consecutive_breach_count(["Critical", "Unknown", "Critical"]) == 1
    assert should_emit_alert(
        ["Warning", "Warning"],
        latest_alert_severity="Warning",
        cooldown_until=NOW + timedelta(minutes=5),
        now=NOW,
    ) == (False, False, 2)


def test_warning_to_critical_escalation_bypasses_cooldown() -> None:
    assert should_emit_alert(
        ["Critical", "Warning"],
        latest_alert_severity="Warning",
        cooldown_until=NOW + timedelta(minutes=50),
        now=NOW,
    ) == (True, True, 2)


def test_message_names_asset_status_signals_price_time_and_attribution() -> None:
    message = build_alert_message(
        symbol="USDC",
        status="Critical",
        score=42.5,
        signals={
            "price_deviation": {
                "available": True,
                "tier": "Critical",
            },
            "holder_concentration": {
                "available": True,
                "tier": "Normal",
            },
        },
        dex_price_usd=0.98,
        captured_at=NOW,
    )
    assert "USDC" in message
    assert "Critical" in message
    assert "42.5/100" in message
    assert "Price deviation" in message
    assert "Holder concentration" not in message
    assert "$0.980000" in message
    assert "Data by CoinGecko API" in message
    assert "detected within the polling interval" in message
    assert "prevents losses" not in message.lower()


def test_channel_payload_shapes() -> None:
    assert telegram_payload("hello", "chat-1") == {
        "chat_id": "chat-1",
        "text": "hello",
        "disable_web_page_preview": True,
    }
    assert discord_payload("hello") == {"content": "hello"}


def test_telegram_delivery_success_and_failure_are_boolean() -> None:
    sent = []

    def success_handler(request: httpx.Request) -> httpx.Response:
        sent.append((request.url.path, request.read()))
        return httpx.Response(200, json={"ok": True, "result": {}})

    client = httpx.Client(transport=httpx.MockTransport(success_handler))
    assert send_telegram(
        "test",
        bot_token="test-token",
        chat_id="42",
        client=client,
    )
    assert sent[0][0].endswith("/sendMessage")
    assert b'"chat_id":"42"' in sent[0][1]
    client.close()

    fail_client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(401, json={"ok": False})
        )
    )
    assert not send_telegram(
        "test",
        bot_token="test-token",
        chat_id="42",
        client=fail_client,
    )
    fail_client.close()


def test_discord_delivery_success_and_transport_failure() -> None:
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request.read())
        return httpx.Response(204)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert send_discord("test", webhook_url="https://discord.test/secret", client=client)
    assert sent == [b'{"content":"test"}']
    client.close()

    def timeout(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network unavailable")

    failing = httpx.Client(transport=httpx.MockTransport(timeout))
    assert not send_discord(
        "test", webhook_url="https://discord.test/secret", client=failing
    )
    failing.close()


def test_unconfigured_channels_skip_without_attempting_network() -> None:
    assert not send_telegram("test", bot_token="", chat_id="")
    assert not send_discord("test", webhook_url="")


def test_log_endpoint_scrubber_drops_query_fragment_and_url_credentials() -> None:
    assert (
        sanitize_log_endpoint("https://rpc.example/path?api-key=do-not-log#fragment")
        == "https://rpc.example/path"
    )
    assert (
        sanitize_log_endpoint("https://user:password@rpc.example/?api-key=x")
        == "https://rpc.example/"
    )
    assert sanitize_log_endpoint("/rpc/method?token=value") == "/rpc/method"


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.rows = []
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def execute(self, query, params=()):
        if "FROM asset_snapshots" in query:
            self.rows = sorted(
                [
                    row
                    for row in self.connection.snapshots
                    if row["captured_at"] <= params[1]
                ],
                key=lambda row: row["captured_at"],
                reverse=True,
            )[:2]
            self.rows = [
                (
                    row["status"],
                    row["captured_at"],
                    row["peg_health_score"],
                    row["signal_scores_json"],
                    row["dex_price_usd"],
                )
                for row in self.rows
            ]
        elif "FROM alerts" in query:
            alert = max(
                self.connection.alerts,
                key=lambda row: row["triggered_at"],
                default=None,
            )
            self.rows = [
                (
                    alert["id"],
                    alert["severity"],
                    alert["cooldown_until"],
                    alert["telegram_delivered"],
                    alert["discord_delivered"],
                    alert["triggered_at"],
                )
            ] if alert else []
        elif "INSERT INTO alerts" in query:
            alert = {
                "id": len(self.connection.alerts) + 1,
                "stablecoin_id": params[0],
                "triggered_at": params[1],
                "severity": params[2],
                "previous_status": params[3],
                "new_status": params[4],
                "peg_health_score": params[5],
                "trigger_reason": params[6],
                "consecutive_breaches": params[7],
                "telegram_delivered": False,
                "discord_delivered": False,
                "cooldown_until": None,
            }
            self.connection.alerts.append(alert)
            self.rows = [(alert["id"],)]
        elif "UPDATE alerts" in query:
            delivered_telegram, delivered_discord, cooldown_until, alert_id = params
            for alert in self.connection.alerts:
                if alert["id"] == alert_id:
                    alert["telegram_delivered"] = delivered_telegram
                    alert["discord_delivered"] = delivered_discord
                    alert["cooldown_until"] = cooldown_until
                    self.rowcount = 1

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class FakeConnection:
    def __init__(self, snapshots):
        self.snapshots = snapshots
        self.alerts = []

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        return None


def test_persistent_alert_writes_false_delivery_flags_when_channels_unset(monkeypatch) -> None:
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.delenv("DISCORD_WEBHOOK_URL", raising=False)
    previous_time = NOW - timedelta(minutes=10)
    current_time = NOW
    shared = {
        "peg_health_score": 48.0,
        "signal_scores_json": {
            "signals": {
                "price_deviation": {
                    "available": True,
                    "tier": "Critical",
                }
            }
        },
        "dex_price_usd": 0.98,
    }
    snapshots = [
        {"status": "Critical", "captured_at": current_time, **shared},
        {"status": "Warning", "captured_at": previous_time, **shared},
    ]
    connection = FakeConnection(snapshots)
    fired = process_asset_alert(
        connection,
        stablecoin_id=12,
        symbol="USDC",
        snapshot={
            "status": "Critical",
            "captured_at": current_time,
            **shared,
        },
        now=current_time,
    )
    assert fired is True
    assert len(connection.alerts) == 1
    assert connection.alerts[0]["severity"] == "Critical"
    assert connection.alerts[0]["consecutive_breaches"] == 2
    assert connection.alerts[0]["telegram_delivered"] is False
    assert connection.alerts[0]["discord_delivered"] is False
    assert connection.alerts[0]["cooldown_until"] is None

    repeated = process_asset_alert(
        connection,
        stablecoin_id=12,
        symbol="USDC",
        snapshot={
            "status": "Critical",
            "captured_at": current_time + timedelta(minutes=1),
            **shared,
        },
        now=current_time + timedelta(minutes=1),
    )
    assert repeated is False
    assert len(connection.alerts) == 1
