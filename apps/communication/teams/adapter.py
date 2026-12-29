"""
Microsoft Teams Production Automation Adapter
Provides full-capability browser automation for https://teams.microsoft.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.communication.teams.selectors import TEAMS_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.teams")


class TeamsBot(BaseWebAppBot):
    """Production automation adapter for Microsoft Teams."""

    app_id = "teams"
    app_name = "Microsoft Teams"
    category = "communication"
    default_url = "https://teams.microsoft.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "login.microsoftonline.com" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, TEAMS_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="teams_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, TEAMS_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="teams_auth_indicators")
        has_nav = auth_indicator is not None and auth_indicator.count() > 0

        authenticated = (not is_login) and has_nav

        return HealthStatus(
            ok=authenticated,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_nav": has_nav,
                "is_login_page": is_login,
                "is_guest_mode": (not is_login) and (not has_nav),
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
            print("   Please sign in to Microsoft Teams in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Teams session readiness...")
            for _ in range(20):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Teams verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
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

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _send_message(self, text: str) -> BotResult:
        """Sends message in current Teams conversation."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot send message: Teams is not authenticated. Run 'python bot.py teams login' first.",
                action="send_message",
            )

        if not text:
            return BotResult(success=False, error="Message cannot be empty.", action="send_message")

        msg_box, _ = locators.find(self.page, TEAMS_SELECTORS["chat_input"], timeout_ms=3000, element_key="teams_chat_input")
        if not msg_box:
            return BotResult(success=False, error="Could not locate Teams message input box.", action="send_message")

        msg_box.click()
        HumanMovement.type_text(msg_box, text)
        time.sleep(0.3)
        self.page.keyboard.press("Enter")
        time.sleep(1.0)

        return BotResult(
            success=True,
            text=f"✅ Dispatched Teams message: '{text[:50]}...'",
            data={"text": text},
            action="send_message",
        )

    def _read_messages(self) -> BotResult:
        """Reads recent messages."""
        msg_els = self.page.locator('div[data-tid="chat-pane-message"], div.ui-chat__message__content').all()
        messages = []
        for m in msg_els[-15:]:
            txt = m.inner_text().strip()
            if txt:
                messages.append(txt)

        lines = [f"Found {len(messages)} recent Teams messages:"]
        for msg in messages:
            lines.append(f"  • {msg}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"messages": messages},
            action="read_messages",
        )
