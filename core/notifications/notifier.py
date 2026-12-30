"""Operator notifications: Windows toast (PowerShell, zero deps), webhook (httpx), and future Telegram hook."""
from __future__ import annotations

import logging
import os
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

log = logging.getLogger("core.notifications.notifier")


@dataclass
class NotificationEvent:
    title: str
    body: str
    level: str = "info"  # "info" | "warning" | "error"
    mission_id: str = ""
    pause_state: str = ""
    challenge_kind: str = ""
    guidance: str = ""
    screenshot_path: str = ""
    url: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


class NotificationChannel(Protocol):
    def send(self, event: NotificationEvent) -> bool: ...


class WindowsToastNotifier:
    """Zero-dependency native Windows toast notification via PowerShell."""

    def __init__(self, app_id: str = "WebBot Control"):
        self.app_id = app_id

    def send(self, event: NotificationEvent) -> bool:
        if sys.platform != "win32":
            return False
        title = (event.title or "WebBot").replace("'", "''")[:120]
        body = (event.body or "").replace("'", "''")[:300]
        ps_script = (
            "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null; "
            "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null; "
            "$xml = New-Object Windows.Data.Xml.Dom.XmlDocument; "
            f"$xml.LoadXml('<toast><visual><binding template=\"ToastText02\"><text id=\"1\">{title}</text><text id=\"2\">{body}</text></binding></visual></toast>'); "
            f"$toast = [Windows.UI.Notifications.ToastNotification]::new($xml); "
            f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{self.app_id}').Show($toast);"
        )
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_script],
                capture_output=True,
                timeout=8,
                check=False,
            )
            return proc.returncode == 0
        except (OSError, subprocess.SubprocessError) as exc:
            log.debug("WIN_TOAST_FAILED error=%r", exc)
            return False


class WebhookNotifier:
    """Posts structured alert JSON to WEBBOT_WEBHOOK_URL (Discord/Slack/relay) via httpx."""

    def __init__(self, webhook_url: str | None = None, timeout: float = 5.0):
        self.webhook_url = webhook_url or os.getenv("WEBBOT_WEBHOOK_URL", "")
        self.timeout = timeout

    def send(self, event: NotificationEvent) -> bool:
        if not self.webhook_url:
            return False
        try:
            import httpx
            payload: dict[str, Any] = {
                "title": event.title,
                "text": f"**{event.title}**\n{event.body}" + (f"\nNext: {event.guidance}" if event.guidance else ""),
                "content": f"**{event.title}**\n{event.body}" + (f"\nNext: {event.guidance}" if event.guidance else ""),
                "level": event.level,
                "mission_id": event.mission_id,
                "pause_state": event.pause_state,
                "challenge_kind": event.challenge_kind,
                "guidance": event.guidance,
                "screenshot_path": event.screenshot_path,
                "url": event.url,
                "timestamp": event.timestamp,
            }
            resp = httpx.post(self.webhook_url, json=payload, timeout=self.timeout)
            return 200 <= resp.status_code < 300
        except Exception as exc:  # noqa: BLE001
            log.debug("WEBHOOK_NOTIFY_FAILED error=%r", exc)
            return False


class TelegramNotifier:
    """Future-ready Telegram Bot API notifier (inactive until TELEGRAM_BOT_TOKEN & TELEGRAM_CHAT_ID are set)."""

    def __init__(self, bot_token: str | None = None, chat_id: str | None = None, timeout: float = 5.0):
        self.bot_token = bot_token or os.getenv("TELEGRAM_BOT_TOKEN", "")
        self.chat_id = chat_id or os.getenv("TELEGRAM_CHAT_ID", "")
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self.bot_token and self.chat_id)

    def send(self, event: NotificationEvent) -> bool:
        if not self.configured:
            return False
        try:
            from pathlib import Path

            import httpx
            text = f"[{event.level.upper()}] {event.title}"
            if event.challenge_kind:
                text += f" [{event.challenge_kind.upper()}]"
            text += f"\n{event.body}"
            if event.guidance:
                text += f"\nAction needed: {event.guidance}"
            if event.mission_id:
                text += f"\nMission: {event.mission_id}"
            ss = Path(event.screenshot_path) if event.screenshot_path else None
            if ss and ss.exists() and ss.is_file():
                with ss.open("rb") as fh:
                    resp = httpx.post(
                        f"https://api.telegram.org/bot{self.bot_token}/sendPhoto",
                        data={"chat_id": self.chat_id, "caption": text[:1000]},
                        files={"photo": (ss.name, fh, "image/png")},
                        timeout=max(self.timeout, 10.0),
                    )
                return 200 <= resp.status_code < 300
            api_url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
            resp = httpx.post(api_url, json={"chat_id": self.chat_id, "text": text}, timeout=self.timeout)
            return 200 <= resp.status_code < 300
        except Exception as exc:  # noqa: BLE001
            log.debug("TELEGRAM_NOTIFY_FAILED error=%r", exc)
            return False


class CompositeNotifier:
    """Fault-isolated fan-out dispatcher over multiple NotificationChannel instances."""

    def __init__(self, channels: list[NotificationChannel] | None = None):
        self.channels: list[NotificationChannel] = list(channels) if channels is not None else [
            WindowsToastNotifier(),
            WebhookNotifier(),
            TelegramNotifier(),
        ]

    def notify(self, event: NotificationEvent) -> dict[str, bool]:
        outcomes: dict[str, bool] = {}
        for ch in self.channels:
            name = type(ch).__name__
            try:
                outcomes[name] = bool(ch.send(event))
            except Exception as exc:  # noqa: BLE001
                log.debug("NOTIFY_CHANNEL_FAILED channel=%s error=%r", name, exc)
                outcomes[name] = False
        return outcomes
