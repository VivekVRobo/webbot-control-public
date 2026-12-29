"""
Grok Production Automation Adapter
Provides full-capability browser automation for https://grok.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Generator
from typing import ClassVar

from apps.ai.grok.selectors import GROK_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.grok")


class GrokBot(BaseWebAppBot):
    """Production automation adapter for Grok (xAI)."""

    app_id = "grok"
    app_name = "Grok AI"
    category = "ai"
    default_url = "https://grok.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.CHAT,
        BotCapability.STREAM,
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url or "/signin" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, GROK_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="grok_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, GROK_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="grok_auth_indicators")
        has_user = auth_indicator is not None and auth_indicator.count() > 0

        # Grok may allow limited free turns or require login
        authenticated = (not is_login) and has_user

        return HealthStatus(
            ok=True,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_user": has_user,
                "is_login_page": is_login,
                "is_guest_mode": (not is_login) and (not has_user),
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
            print("   Please sign in to Grok in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Grok session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Grok verified at {status.active_url}")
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

        if action in ("chat", "send", "prompt"):
            prompt = kwargs.get("prompt") or kwargs.get("text") or kwargs.get("message") or kwargs.get("payload") or ""
            return self._chat(prompt)

        elif action in ("stream", "chat_stream"):
            prompt = kwargs.get("prompt") or kwargs.get("text") or kwargs.get("message") or kwargs.get("payload") or ""
            return self._chat_stream_result(prompt)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _chat(self, prompt: str) -> BotResult:
        """Sends prompt to Grok and collects response."""
        if not prompt:
            return BotResult(success=False, error="Prompt cannot be empty.", action="chat")

        chat_in, _ = locators.find(self.page, GROK_SELECTORS["chat_input"], timeout_ms=3000, element_key="grok_chat_input")
        if not chat_in:
            return BotResult(success=False, error="Could not locate Grok chat input.", action="chat")

        chat_in.click()
        HumanMovement.type_text(chat_in, prompt)
        time.sleep(0.3)
        self.page.keyboard.press("Enter")
        time.sleep(2.0)

        # Wait for completion
        for _ in range(45):
            stop_btn, _ = locators.find(self.page, GROK_SELECTORS["stream_indicator"], timeout_ms=600, element_key="grok_stream_indicator")
            if not stop_btn or stop_btn.count() == 0:
                break
            time.sleep(1.0)

        time.sleep(1.0)
        responses = self.page.locator('div[data-message-author-role="assistant"], div.message-bubble, div.prose').all()
        last_text = responses[-1].inner_text().strip() if responses else ""

        return BotResult(
            success=True,
            text=last_text,
            data={"prompt": prompt, "response": last_text},
            action="chat",
        )

    def _chat_stream_result(self, prompt: str) -> BotResult:
        """Executes streaming response and returns final output."""
        chunks = list(self.stream_response(prompt))
        full_text = "".join(chunks)
        return BotResult(
            success=True,
            text=full_text,
            data={"prompt": prompt, "response": full_text},
            action="stream",
        )

    def stream(self, message: str, **kwargs) -> Generator[str, None, None]:
        if not self._is_started:
            self.start()
        yield from self.stream_response(message)

    def stream_response(self, prompt: str) -> Generator[str, None, None]:
        """Streams Grok response incrementally."""
        chat_in, _ = locators.find(self.page, GROK_SELECTORS["chat_input"], timeout_ms=3000, element_key="grok_chat_input")
        if not chat_in:
            yield "Error: Could not locate Grok chat input."
            return

        chat_in.click()
        HumanMovement.type_text(chat_in, prompt)
        time.sleep(0.3)
        self.page.keyboard.press("Enter")
        time.sleep(2.0)

        prev_len = 0
        for _ in range(90):
            responses = self.page.locator('div[data-message-author-role="assistant"], div.message-bubble, div.prose').all()
            if responses:
                curr_text = responses[-1].inner_text().strip()
                if len(curr_text) > prev_len:
                    yield curr_text[prev_len:]
                    prev_len = len(curr_text)

            stop_btn, _ = locators.find(self.page, GROK_SELECTORS["stream_indicator"], timeout_ms=600, element_key="grok_stream_indicator")
            if not stop_btn or stop_btn.count() == 0:
                time.sleep(1.0)
                # Check one final time
                responses = self.page.locator('div[data-message-author-role="assistant"], div.message-bubble, div.prose').all()
                if responses:
                    final_text = responses[-1].inner_text().strip()
                    if len(final_text) > prev_len:
                        yield final_text[prev_len:]
                break
            time.sleep(0.5)
