"""
Discord Web Production Automation Adapter
Provides full-capability browser automation for https://discord.com/app across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.communication.discord.selectors import DISCORD_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.discord")


class DiscordBot(BaseWebAppBot):
    """Production automation adapter for Discord Web."""

    app_id = "discord"
    app_name = "Discord Web"
    category = "communication"
    default_url = "https://discord.com/app"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, DISCORD_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="discord_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, DISCORD_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="discord_auth_indicators")
        has_user_area = auth_indicator is not None and auth_indicator.count() > 0

        # Strict authentication determination
        authenticated = (not is_login) and has_user_area

        return HealthStatus(
            ok=authenticated,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_user_area": has_user_area,
                "is_login_page": is_login,
                "is_guest_mode": (not is_login) and (not has_user_area),
            },
        )

    def authenticate(self, manual: bool = True) -> bool:
        if not self._is_started:
            self.start()
        status = self.health_check()
        if status.authenticated:
            return True
        if manual:
            print("=" * 65)
            print(f"🔑 {self.app_name} AUTHENTICATION REQUIRED")
            print("   Please log in to Discord (scan QR or credentials) and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Discord session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Discord verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            if not final_status.authenticated:
                print(f"⚠️ Verification failed: url='{final_status.active_url}'")
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("send_message", "send", "chat"):
            text = kwargs.get("text") or kwargs.get("payload") or kwargs.get("message") or ""
            return self._send_message(text)

        elif action in ("read_messages", "messages", "read"):
            return self._read_messages()

        elif action in ("list_channels", "channels"):
            return self._list_channels()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _send_message(self, text: str) -> BotResult:
        """Sends a message into the currently open channel."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot send message: Discord is not authenticated. Run 'python bot.py discord login' first.",
                action="send_message",
            )

        if not text:
            return BotResult(success=False, error="Cannot send empty message.", action="send_message")

        chat_input, _ = locators.find(self.page, DISCORD_SELECTORS["chat_input"], timeout_ms=3000, element_key="discord_chat_input")
        if not chat_input:
            return BotResult(success=False, error="Could not locate Discord chat input box.", action="send_message")

        chat_input.click()
        HumanMovement.type_text(chat_input, text)
        time.sleep(0.3)
        self.page.keyboard.press("Enter")
        time.sleep(1.0)

        return BotResult(
            success=True,
            text=f"✅ Dispatched Discord message: '{text[:50]}...'",
            data={"text": text},
            action="send_message",
        )

    def _read_messages(self) -> BotResult:
        """Reads recent messages in active channel."""
        msg_elements = self.page.locator('div[class*="messageContent"]').all()
        messages = []
        for m in msg_elements[-15:]:
            txt = m.inner_text().strip()
            if txt:
                messages.append(txt)

        lines = [f"Found {len(messages)} recent Discord messages:"]
        for m in messages:
            lines.append(f"  • {m}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"messages": messages},
            action="read_messages",
        )

    def _list_channels(self) -> BotResult:
        """Lists channels visible in the active server."""
        channel_els = self.page.locator('a[data-list-item-id^="channels___"]').all()
        channels = []
        for c in channel_els[:20]:
            name = c.inner_text().strip().split("\n")[0]
            href = c.get_attribute("href") or ""
            if name:
                channels.append({"name": name, "url": f"https://discord.com{href}" if href else ""})

        lines = [f"Found {len(channels)} channels in active server:"]
        for ch in channels:
            lines.append(f"  # {ch['name']}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"channels": channels},
            action="list_channels",
        )
