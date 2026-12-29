"""
Cohere Coral Production Automation Adapter
Provides full-capability browser automation for https://coral.cohere.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.ai.cohere.selectors import COHERE_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.cohere")


class CohereBot(BaseWebAppBot):
    """Production automation adapter for Cohere Coral."""

    app_id = "cohere"
    app_name = "Cohere Coral"
    category = "ai"
    default_url = "https://coral.cohere.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.CHAT,
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, COHERE_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="cohere_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, COHERE_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="cohere_auth_indicators")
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
            print("   Please sign in to Cohere in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Cohere session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Cohere verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("chat", "send", "prompt"):
            prompt = kwargs.get("prompt") or kwargs.get("text") or kwargs.get("message") or kwargs.get("payload") or ""
            return self._chat(prompt)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _chat(self, prompt: str) -> BotResult:
        """Sends prompt to Cohere Coral."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot chat: Cohere is not authenticated. Run 'python bot.py cohere login' first.",
                action="chat",
            )

        chat_in, _ = locators.find(self.page, COHERE_SELECTORS["chat_input"], timeout_ms=3000, element_key="cohere_chat_input")
        if not chat_in:
            return BotResult(success=False, error="Could not locate Cohere chat input.", action="chat")

        chat_in.click()
        HumanMovement.type_text(chat_in, prompt)
        time.sleep(0.3)
        self.page.keyboard.press("Enter")
        time.sleep(3.0)

        responses = self.page.locator('div[data-testid="message-assistant"], div.markdown-body').all()
        last_text = responses[-1].inner_text().strip() if responses else ""

        return BotResult(
            success=True,
            text=last_text,
            data={"prompt": prompt, "response": last_text},
            action="chat",
        )
