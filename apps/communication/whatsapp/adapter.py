"""
WhatsApp Web Production Automation Adapter
Provides full-capability browser automation for https://web.whatsapp.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.communication.whatsapp.selectors import WHATSAPP_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.whatsapp")


class WhatsAppBot(BaseWebAppBot):
    """Production automation adapter for WhatsApp Web."""

    app_id = "whatsapp"
    app_name = "WhatsApp Web"
    category = "communication"
    default_url = "https://web.whatsapp.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url

        # Check for QR code (indicates not logged in)
        login_marker, _ = locators.find(self.page, WHATSAPP_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="whatsapp_login_screen_markers")
        has_qr = login_marker is not None and login_marker.count() > 0

        # Check for chat list or app side panel
        auth_indicator, _ = locators.find(self.page, WHATSAPP_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="whatsapp_auth_indicators")
        has_chat_ui = auth_indicator is not None and auth_indicator.count() > 0

        authenticated = (not has_qr) and has_chat_ui

        return HealthStatus(
            ok=authenticated,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_qr_code": has_qr,
                "has_chat_ui": has_chat_ui,
                "is_guest_mode": (not has_qr) and (not has_chat_ui),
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
            print("   Please scan the QR code with WhatsApp on your phone and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying WhatsApp Web session readiness...")
            for _ in range(25):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ WhatsApp Web verified at {status.active_url}")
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
            recipient = kwargs.get("recipient") or kwargs.get("to") or kwargs.get("contact") or ""
            text = kwargs.get("text") or kwargs.get("payload") or kwargs.get("message") or ""
            return self._send_message(recipient, text)

        elif action in ("read_messages", "messages", "read"):
            return self._read_messages()

        elif action in ("search_chat", "search"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("name") or kwargs.get("payload") or ""
            return self._search_chat(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search_chat(self, name: str) -> BotResult:
        """Finds and clicks a chat by recipient name."""
        search_box, _ = locators.find(self.page, WHATSAPP_SELECTORS["search_input"], timeout_ms=3000, element_key="whatsapp_search_input")
        if not search_box:
            return BotResult(success=False, error="Could not locate search box.", action="search_chat")

        search_box.click()
        HumanMovement.type_text(search_box, name)
        time.sleep(1.2)
        self.page.keyboard.press("Enter")
        time.sleep(1.0)
        return BotResult(success=True, text=f"Opened chat for '{name}'", action="search_chat")

    def _send_message(self, recipient: str, text: str) -> BotResult:
        """Sends a message to recipient or current chat."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot send message: WhatsApp Web is not authenticated. Run 'python bot.py whatsapp login' first.",
                action="send_message",
            )

        if not text:
            return BotResult(success=False, error="Cannot send empty message.", action="send_message")

        if recipient:
            self._search_chat(recipient)

        msg_box, _ = locators.find(self.page, WHATSAPP_SELECTORS["message_input"], timeout_ms=3000, element_key="whatsapp_message_input")
        if not msg_box:
            return BotResult(success=False, error="Could not locate message input box.", action="send_message")

        msg_box.click()
        HumanMovement.type_text(msg_box, text)
        time.sleep(0.3)
        self.page.keyboard.press("Enter")
        time.sleep(1.0)

        return BotResult(
            success=True,
            text=f"✅ Dispatched WhatsApp message: '{text[:50]}...'",
            data={"recipient": recipient, "text": text},
            action="send_message",
        )

    def _read_messages(self) -> BotResult:
        """Reads recent messages in active WhatsApp chat."""
        msg_elements = self.page.locator('div.message-in, div.message-out').all()
        messages = []
        for m in msg_elements[-15:]:
            txt = m.inner_text().strip()
            if txt:
                messages.append(txt.replace("\n", " "))

        lines = [f"Found {len(messages)} recent WhatsApp messages:"]
        for m in messages:
            lines.append(f"  • {m}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"messages": messages},
            action="read_messages",
        )
