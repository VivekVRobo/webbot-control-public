"""
Mistral Le Chat Production Automation Adapter
Provides full-capability browser automation for https://chat.mistral.ai across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Generator
from typing import ClassVar

from apps.ai.mistral.selectors import MISTRAL_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.mistral")


class MistralBot(BaseWebAppBot):
    """Production automation adapter for Mistral Le Chat."""

    app_id = "mistral"
    app_name = "Mistral Le Chat"
    category = "ai"
    default_url = "https://chat.mistral.ai/"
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
        is_login = "/login" in current_url or "/auth" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, MISTRAL_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="mistral_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, MISTRAL_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="mistral_auth_indicators")
        has_user = auth_indicator is not None and auth_indicator.count() > 0

        authenticated = (not is_login) and has_user

        return HealthStatus(
            ok=authenticated,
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
            print("   Please sign in to Mistral Le Chat in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Mistral session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Mistral verified at {status.active_url}")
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
        """Sends prompt to Mistral Le Chat and collects complete response."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot chat: Mistral is not authenticated. Run 'python bot.py mistral login' first.",
                action="chat",
            )

        if not prompt:
            return BotResult(success=False, error="Prompt cannot be empty.", action="chat")

        chat_in, _ = locators.find(self.page, MISTRAL_SELECTORS["chat_input"], timeout_ms=3000, element_key="mistral_chat_input")
        if not chat_in:
            return BotResult(success=False, error="Could not locate Mistral chat input.", action="chat")

        chat_in.click()
        HumanMovement.type_text(chat_in, prompt)
        time.sleep(0.3)
        self.page.keyboard.press("Enter")
        time.sleep(2.0)

        # Wait for completion
        for _ in range(45):
            stop_btn, _ = locators.find(self.page, MISTRAL_SELECTORS["stream_indicator"], timeout_ms=600, element_key="mistral_stream_indicator")
            if not stop_btn or stop_btn.count() == 0:
                break
            time.sleep(1.0)

        time.sleep(1.0)
        responses = self.page.locator('div[data-message-author-role="assistant"], div.prose').all()
        last_text = responses[-1].inner_text().strip() if responses else ""

        return BotResult(
            success=True,
            text=last_text,
            data={"prompt": prompt, "response": last_text},
            action="chat",
        )

    def _chat_stream_result(self, prompt: str) -> BotResult:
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
        chat_in, _ = locators.find(self.page, MISTRAL_SELECTORS["chat_input"], timeout_ms=3000, element_key="mistral_chat_input")
        if not chat_in:
            yield "Error: Could not locate Mistral chat input."
            return

        chat_in.click()
        HumanMovement.type_text(chat_in, prompt)
        time.sleep(0.3)
        self.page.keyboard.press("Enter")
        time.sleep(2.0)

        prev_len = 0
        for _ in range(90):
            responses = self.page.locator('div[data-message-author-role="assistant"], div.prose').all()
            if responses:
                curr_text = responses[-1].inner_text().strip()
                if len(curr_text) > prev_len:
                    yield curr_text[prev_len:]
                    prev_len = len(curr_text)

            stop_btn, _ = locators.find(self.page, MISTRAL_SELECTORS["stream_indicator"], timeout_ms=600, element_key="mistral_stream_indicator")
            if not stop_btn or stop_btn.count() == 0:
                time.sleep(1.0)
                responses = self.page.locator('div[data-message-author-role="assistant"], div.prose').all()
                if responses:
                    final_text = responses[-1].inner_text().strip()
                    if len(final_text) > prev_len:
                        yield final_text[prev_len:]
                break
            time.sleep(0.5)
