"""
DeepSeek AI Production Automation Adapter
Provides full-capability browser automation for https://chat.deepseek.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Generator
from pathlib import Path
from typing import ClassVar

from apps.ai.deepseek.selectors import DEEPSEEK_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.deepseek")


class DeepSeekBot(BaseWebAppBot):
    """Production automation adapter for DeepSeek AI."""

    app_id = "deepseek"
    app_name = "DeepSeek AI"
    category = "ai"
    default_url = "https://chat.deepseek.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.CHAT,
        BotCapability.STREAM,
        BotCapability.MODEL_SWITCH,
        BotCapability.WEB_SEARCH,
        BotCapability.CONVERSATION_MANAGEMENT,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url

        # 1. Cloudflare / verification check
        is_cloudflare = "__cf_chl_rt_tk" in current_url or "_chl_rt_tk" in current_url

        # 2. Login markers
        is_login = "/sign_in" in current_url or "/login" in current_url
        if not is_login and not is_cloudflare:
            login_marker, _ = locators.find(self.page, DEEPSEEK_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="deepseek_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        # 3. Composer detection
        composer, _ = locators.find(self.page, DEEPSEEK_SELECTORS["composer"], timeout_ms=3000, element_key="deepseek_composer")

        # 4. Account menu detection (proves ACTUAL login)
        auth_indicator, _ = locators.find(self.page, DEEPSEEK_SELECTORS["auth_indicators"], timeout_ms=1000, element_key="deepseek_auth_indicators")
        has_account = auth_indicator is not None and auth_indicator.count() > 0

        # Honest decision: user is authenticated only if account indicator present and not on login page
        authenticated = (not is_login) and (not is_cloudflare) and has_account

        return HealthStatus(
            ok=authenticated,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "composer_available": composer is not None,
                "has_account": has_account,
                "is_login_page": is_login,
                "is_cloudflare": is_cloudflare,
                "is_guest_mode": (composer is not None) and (not has_account) and (not is_login),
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
            print("   Please log in in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying authentication and screen readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Authentication verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            if not final_status.authenticated:
                print(f"⚠️ Verification failed: url='{final_status.active_url}', composer_ready={final_status.details.get('composer_available')}")
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action == "send":
            msg = kwargs.get("message") or kwargs.get("prompt") or kwargs.get("payload") or ""
            model = kwargs.get("model")
            timeout = kwargs.get("timeout", 300.0)
            if model:
                self._switch_model(model)
            text_out = self._send_and_read(msg, timeout=timeout)
            return BotResult(success=True, text=text_out, action="send")

        elif action in ("toggle_deepthink", "r1"):
            return self._toggle_deepthink()

        elif action in ("toggle_search", "search"):
            return self._toggle_search()

        elif action == "switch_model":
            model_name = kwargs.get("model") or kwargs.get("payload") or ""
            return self._switch_model(model_name)

        elif action in ("new_chat", "reset"):
            self._start_new_chat()
            return BotResult(success=True, text="New DeepSeek conversation started", action="new_chat")

        elif action in ("history", "list_conversations", "conversations"):
            return self._list_conversations()

        elif action == "open_conversation":
            chat_id = kwargs.get("chat_id") or kwargs.get("payload") or ""
            return self._open_conversation(chat_id)

        elif action == "export":
            out_file = kwargs.get("output_path") or kwargs.get("payload") or "deepseek_conversation.json"
            return self._export_conversation(out_file)

        elif action == "stop":
            stopped = self._stop_generation()
            return BotResult(success=stopped, text="Stop generation signal dispatched", action="stop")

        raise NotImplementedError(f"Action '{action}' not supported by {self.app_name}")

    def stream(self, message: str, **kwargs) -> Generator[str, None, None]:
        """Streams generated tokens from DeepSeek in real time."""
        if not self._is_started:
            self.start()

        model = kwargs.get("model")
        if model:
            self._switch_model(model)

        timeout = kwargs.get("timeout", 300.0)
        composer, _ = locators.wait(self.page, DEEPSEEK_SELECTORS["composer"], timeout_ms=10000, element_key="deepseek_composer")
        composer.click()
        HumanMovement.type_text(composer, message)
        time.sleep(0.3)

        send_btn, _ = locators.find(self.page, DEEPSEEK_SELECTORS["send_button"], timeout_ms=1500, element_key="deepseek_send_button")
        if send_btn and send_btn.is_enabled():
            HumanMovement.human_click(send_btn)
        else:
            self.page.keyboard.press("Enter")

        deadline = time.time() + timeout
        last_length = 0
        stable_count = 0
        started_streaming = False


        while time.time() < deadline:
            time.sleep(0.4)
            responses = self.page.locator('div.ds-markdown, div.chat-message, div[class*="message-assistant"]')
            if responses.count() == 0:
                resp, _ = locators.find(self.page, DEEPSEEK_SELECTORS["response_container"], timeout_ms=500, element_key="deepseek_response_container")
                if not resp:
                    continue
                last_resp = resp
            else:
                last_resp = responses.last

            current_text = last_resp.inner_text().strip()
            if not started_streaming and current_text:
                started_streaming = True

            if len(current_text) > last_length:
                chunk = current_text[last_length:]
                last_length = len(current_text)
                stable_count = 0
                yield chunk
            elif started_streaming:
                stable_count += 1
                stop_btn, _ = locators.find(self.page, DEEPSEEK_SELECTORS["stop_button"], timeout_ms=300, element_key="deepseek_stop_button")
                if not stop_btn and stable_count >= 8:
                    break

    def _send_and_read(self, message: str, timeout: float = 300.0) -> str:
        chunks = list(self.stream(message, timeout=timeout))
        
        # Extract formatted markdown with code blocks on completion
        from core.dom_markdown import extract_dom_markdown
        responses = self.page.locator('div.ds-markdown, div.chat-message, div[class*="message-assistant"]')
        if responses.count() > 0:
            final_md = extract_dom_markdown(responses.last)
            if final_md:
                return final_md
        return "".join(chunks)

    def _toggle_deepthink(self) -> BotResult:
        """Toggles DeepSeek R1 DeepThink reasoning mode."""
        btn, _ = locators.find(self.page, DEEPSEEK_SELECTORS["deepthink_toggle"], timeout_ms=2000, element_key="deepseek_deepthink_toggle")
        if not btn:
            return BotResult(success=False, error="DeepThink (R1) toggle button not found on page.", action="toggle_deepthink")
        btn.click()
        time.sleep(0.3)
        return BotResult(success=True, text="Toggled DeepSeek DeepThink (R1) reasoning mode", action="toggle_deepthink")

    def _toggle_search(self) -> BotResult:
        """Toggles DeepSeek web search mode."""
        btn, _ = locators.find(self.page, DEEPSEEK_SELECTORS["search_toggle"], timeout_ms=2000, element_key="deepseek_search_toggle")
        if not btn:
            return BotResult(success=False, error="Web search toggle button not found on page.", action="toggle_search")
        btn.click()
        time.sleep(0.3)
        return BotResult(success=True, text="Toggled DeepSeek web search mode", action="toggle_search")

    def _switch_model(self, model_name: str) -> BotResult:
        """Handles switching between DeepSeek-V3 and DeepSeek-R1."""
        if "r1" in model_name.lower() or "think" in model_name.lower():
            return self._toggle_deepthink()
        elif "search" in model_name.lower():
            return self._toggle_search()
        return BotResult(success=True, text=f"Model set to {model_name}", data={"model": model_name}, action="switch_model")

    def _start_new_chat(self) -> None:
        btn, _ = locators.find(self.page, DEEPSEEK_SELECTORS["new_chat_button"], timeout_ms=2000, element_key="deepseek_new_chat_button")
        if btn and btn.is_visible():
            btn.click()
        else:
            self.page.goto("https://chat.deepseek.com/")
        time.sleep(1.0)

    def _list_conversations(self) -> BotResult:
        """Lists recent conversations from the sidebar."""
        links = self.page.locator(DEEPSEEK_SELECTORS["sidebar_conversations"][0]).all()
        conversations = []
        for l in links[:30]:
            try:
                title = l.inner_text().strip().split("\n")[0]
                href = l.get_attribute("href") or ""
                if title:
                    conversations.append({"title": title, "url": f"https://chat.deepseek.com{href}" if href else ""})
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        lines = [f"Found {len(conversations)} conversations in DeepSeek sidebar:"]
        for c in conversations[:15]:
            lines.append(f"  • {c['title']}")
        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"conversations": conversations, "count": len(conversations)},
            action="list_conversations",
        )

    def _open_conversation(self, chat_id_or_url: str) -> BotResult:
        target_url = chat_id_or_url if chat_id_or_url.startswith("http") else f"https://chat.deepseek.com/a/chat/s/{chat_id_or_url}"
        self.page.goto(target_url, wait_until="domcontentloaded")
        time.sleep(2.0)
        composer, _ = locators.find(self.page, DEEPSEEK_SELECTORS["composer"], timeout_ms=5000, element_key="deepseek_composer")
        if composer:
            return BotResult(success=True, text=f"Opened DeepSeek chat: {target_url}", data={"url": target_url}, action="open_conversation")
        return BotResult(success=False, error=f"Chat failed to load at {target_url}", action="open_conversation")

    def _export_conversation(self, output_path: str) -> BotResult:
        users = [u.inner_text().strip() for u in self.page.locator(DEEPSEEK_SELECTORS["conversation_turn_user"][0]).all()]
        assistants = [a.inner_text().strip() for a in self.page.locator(DEEPSEEK_SELECTORS["conversation_turn_assistant"][0]).all()]

        turns = []
        max_len = max(len(users), len(assistants))
        for i in range(max_len):
            u_text = users[i] if i < len(users) else ""
            a_text = assistants[i] if i < len(assistants) else ""
            turns.append({"turn": i + 1, "user": u_text, "assistant": a_text})

        out_p = Path(output_path)
        if out_p.suffix == ".md":
            md_lines = ["# DeepSeek Conversation Export\n"]
            for t in turns:
                md_lines.append(f"### User Turn {t['turn']}\n{t['user']}\n")
                md_lines.append(f"### DeepSeek Response\n{t['assistant']}\n---\n")
            out_p.write_text("\n".join(md_lines), encoding="utf-8")
        else:
            out_p.write_text(json.dumps({"url": self.page.url, "turns": turns}, indent=2), encoding="utf-8")

        return BotResult(
            success=True,
            text=f"Exported {len(turns)} turns to {output_path}",
            data={"file": str(out_p.resolve()), "turns_count": len(turns)},
            action="export",
        )

    def _stop_generation(self) -> bool:
        stop_btn, _ = locators.find(self.page, DEEPSEEK_SELECTORS["stop_button"], timeout_ms=1000, element_key="deepseek_stop_button")
        if stop_btn and stop_btn.is_visible():
            stop_btn.click()
            return True
        return False
