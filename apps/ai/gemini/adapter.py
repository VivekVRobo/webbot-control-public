"""
Google Gemini Production Automation Adapter
Provides full-capability browser automation for https://gemini.google.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Generator
from pathlib import Path
from typing import ClassVar

from apps.ai.gemini.selectors import GEMINI_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.gemini")


class GeminiBot(BaseWebAppBot):
    """Production automation bot for Google Gemini."""

    app_id = "gemini"
    app_name = "Google Gemini"
    category = "ai"
    default_url = "https://gemini.google.com/app"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.CHAT,
        BotCapability.STREAM,
        BotCapability.FILE_UPLOAD,
        BotCapability.MODEL_SWITCH,
        BotCapability.CONVERSATION_MANAGEMENT,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "accounts.google.com" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, GEMINI_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="gemini_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        composer, _ = locators.find(self.page, GEMINI_SELECTORS["composer"], timeout_ms=3500, element_key="gemini_composer")
        auth_indicator, _ = locators.find(self.page, GEMINI_SELECTORS["auth_indicators"], timeout_ms=1000, element_key="gemini_auth_indicators")
        has_account_menu = auth_indicator is not None and auth_indicator.count() > 0

        is_app_url = "/app" in current_url
        authenticated = (not is_login) and has_account_menu and (composer is not None or is_app_url)

        return HealthStatus(
            ok=authenticated,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "composer_available": composer is not None,
                "has_account_menu": has_account_menu,
                "is_login_page": is_login,
                "is_app_url": is_app_url,
                "is_guest_mode": (composer is not None) and (not has_account_menu) and (not is_login),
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
            print("🔑 GOOGLE GEMINI AUTHENTICATION REQUIRED")
            print("   Please sign in to your Google Account in the browser window.")
            print("   Press Enter in this terminal once Gemini loads...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying authentication and chat screen readiness...")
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

        elif action == "upload":
            file_path = kwargs.get("file_path") or kwargs.get("path") or kwargs.get("payload")
            prompt = kwargs.get("prompt") or ""
            text_out = self._upload_and_send(file_path, prompt)
            return BotResult(success=True, text=text_out, action="upload")

        elif action == "switch_model":
            model_name = kwargs.get("model") or kwargs.get("payload") or ""
            return self._switch_model(model_name)

        elif action in ("new_chat", "reset"):
            self._start_new_chat()
            return BotResult(success=True, text="New Gemini conversation started", action="new_chat")

        elif action in ("history", "list_conversations", "conversations"):
            return self._list_conversations()

        elif action == "open_conversation":
            chat_id = kwargs.get("chat_id") or kwargs.get("payload") or ""
            return self._open_conversation(chat_id)

        elif action == "export":
            out_file = kwargs.get("output_path") or kwargs.get("payload") or "gemini_conversation.json"
            return self._export_conversation(out_file)

        elif action == "stop":
            stopped = self._stop_generation()
            return BotResult(success=stopped, text="Stop generation signal dispatched", action="stop")

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def stream(self, message: str, **kwargs) -> Generator[str, None, None]:
        """Streams generated tokens from Gemini in real time."""
        if not self._is_started:
            self.start()

        model = kwargs.get("model")
        if model:
            self._switch_model(model)

        timeout = kwargs.get("timeout", 300.0)
        composer, _ = locators.wait(self.page, GEMINI_SELECTORS["composer"], timeout_ms=10000, element_key="gemini_composer")

        # Type message
        composer.click()
        HumanMovement.type_text(composer, message)
        time.sleep(0.3)

        # Snapshot existing responses BEFORE sending so multi-turn chats never re-read stale replies
        resp_sel = 'message-content.model-response-text, model-response, div.response-content'
        try:
            initial_responses = self.page.locator(resp_sel).count()
        except Exception:  # noqa: BLE001
            initial_responses = 0

        # Click send or press Enter
        send_btn, _ = locators.find(self.page, GEMINI_SELECTORS["send_button"], timeout_ms=1500, element_key="gemini_send_button")
        if send_btn and send_btn.is_enabled():
            HumanMovement.human_click(send_btn)
        else:
            self.page.keyboard.press("Enter")

        # Stream polling
        deadline = time.time() + timeout
        last_length = 0
        stable_count = 0
        started_streaming = False


        while time.time() < deadline:
            time.sleep(0.5)
            responses = self.page.locator(resp_sel)
            if responses.count() <= initial_responses:
                continue

            last_resp = responses.last
            current_text = last_resp.inner_text().strip()
            clean_check = current_text.replace("\n", " ").strip()
            is_preamble = (
                clean_check in ("Analyzing", "Thinking", "Gemini said", "Show code", "Show code Analyzing Gemini said", "Show code Gemini said")
                or clean_check.startswith("Show code Analyzing")
                or clean_check == "Gemini said"
                or len(clean_check) < 5
            )
            if not started_streaming and current_text and not is_preamble:
                started_streaming = True

            if len(current_text) > last_length:
                chunk = current_text[last_length:]
                last_length = len(current_text)
                stable_count = 0
                yield chunk
            elif started_streaming:
                stable_count += 1
                stop_btn, _ = locators.find(self.page, GEMINI_SELECTORS["stop_button"], timeout_ms=300, element_key="gemini_stop_button")
                if not stop_btn and stable_count >= 8:
                    break
            else:
                stable_count = 0

    def _send_and_read(self, message: str, timeout: float = 300.0) -> str:
        chunks = list(self.stream(message, timeout=timeout))
        
        # After streaming is complete, extract clean markdown with fenced code blocks
        from core.dom_markdown import extract_dom_markdown
        responses = self.page.locator('message-content.model-response-text, model-response, div.response-content')
        if responses.count() > 0:
            final_md = extract_dom_markdown(responses.last)
            if final_md:
                import re
                final_md = re.sub(r"^(Show code\s*)*", "", final_md, flags=re.IGNORECASE).strip()
                final_md = re.sub(r"^(Analyzing\s*)*", "", final_md, flags=re.IGNORECASE).strip()
                final_md = re.sub(r"^Gemini said\s*", "", final_md, flags=re.IGNORECASE).strip()
                return final_md

        full_resp = "".join(chunks).strip()
        import re
        full_resp = re.sub(r"^(Show code\s*)*", "", full_resp, flags=re.IGNORECASE).strip()
        full_resp = re.sub(r"^(Analyzing\s*)*", "", full_resp, flags=re.IGNORECASE).strip()
        full_resp = re.sub(r"^Gemini said\s*", "", full_resp, flags=re.IGNORECASE).strip()
        return full_resp

    def _upload_and_send(self, file_path: str, prompt: str) -> str:
        file_input, _ = locators.find(self.page, GEMINI_SELECTORS["file_input"], timeout_ms=2000, element_key="gemini_file_input")
        if not file_input:
            upload_btn, _ = locators.find(self.page, GEMINI_SELECTORS["upload_button"], timeout_ms=2000, element_key="gemini_upload_button")
            if upload_btn:
                upload_btn.click()
                time.sleep(0.5)
            file_input, _ = locators.wait(self.page, GEMINI_SELECTORS["file_input"], timeout_ms=5000, element_key="gemini_file_input")

        file_input.set_input_files(file_path)
        time.sleep(2.0)  # Wait for upload card to attach
        return self._send_and_read(prompt or "Please analyze this uploaded file.")

    def _start_new_chat(self) -> None:
        btn, _ = locators.find(self.page, GEMINI_SELECTORS["new_chat_button"], timeout_ms=2000, element_key="gemini_new_chat_button")
        if btn and btn.is_visible():
            btn.click()
        else:
            self.page.goto("https://gemini.google.com/app")
        time.sleep(1.0)

    def _switch_model(self, model_name: str) -> BotResult:
        """Switches model (e.g. Flash, Pro, Advanced)."""
        trigger, _ = locators.find(self.page, GEMINI_SELECTORS["model_selector"], timeout_ms=2000, element_key="gemini_model_selector")
        if not trigger or not trigger.is_visible():
            return BotResult(
                success=False,
                error=f"Model selector not available on {self.page.url}. Only certain Gemini accounts have the model dropdown.",
                action="switch_model",
            )

        current_text = trigger.inner_text().strip()
        if model_name.lower() in current_text.lower():
            return BotResult(success=True, text=f"Model already set to {current_text}", data={"model": current_text}, action="switch_model")

        trigger.click()
        time.sleep(0.5)

        options = self.page.locator('button[role="menuitem"], mat-option, div.mat-mdc-menu-panel button').all()
        target_option = None
        for opt in options:
            txt = opt.inner_text().strip()
            if model_name.lower() in txt.lower():
                target_option = opt
                break

        if not target_option:
            self.page.keyboard.press("Escape")
            available = [o.inner_text().strip() for o in options if o.inner_text().strip()]
            return BotResult(
                success=False,
                error=f"Model '{model_name}' not found. Available options: {', '.join(available)}",
                action="switch_model",
            )

        target_option.click()
        time.sleep(0.5)
        return BotResult(success=True, text=f"Switched Gemini model to: {model_name}", data={"model": model_name}, action="switch_model")

    def _list_conversations(self) -> BotResult:
        """Reads recent conversation threads from Gemini's sidebar."""
        links = self.page.locator('a[data-test-id="conversation-title"], nav a[href*="/app/"], a.conversation-title').all()
        conversations = []
        for l in links[:30]:
            try:
                title = l.inner_text().strip()
                href = l.get_attribute("href") or ""
                if title and href:
                    full_url = f"https://gemini.google.com{href}" if href.startswith("/") else href
                    chat_id = href.split("/")[-1]
                    conversations.append({"title": title, "url": full_url, "id": chat_id})
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        lines = [f"Found {len(conversations)} conversations in Gemini sidebar:"]
        for c in conversations[:15]:
            lines.append(f"  • {c['title']} (ID: {c['id']})")
        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"conversations": conversations, "count": len(conversations)},
            action="list_conversations",
        )

    def _open_conversation(self, chat_id_or_url: str) -> BotResult:
        """Opens a conversation by chat ID or direct URL."""
        target_url = chat_id_or_url if chat_id_or_url.startswith("http") else f"https://gemini.google.com/app/{chat_id_or_url}"
        self.page.goto(target_url, wait_until="domcontentloaded")
        time.sleep(2.0)
        composer, _ = locators.find(self.page, GEMINI_SELECTORS["composer"], timeout_ms=5000, element_key="gemini_composer")
        if composer:
            return BotResult(success=True, text=f"Opened Gemini conversation: {target_url}", data={"url": target_url}, action="open_conversation")
        return BotResult(success=False, error=f"Conversation failed to load at {target_url}", action="open_conversation")

    def _export_conversation(self, output_path: str) -> BotResult:
        """Scrapes turns in the active Gemini conversation and exports them."""
        users = [u.inner_text().strip() for u in self.page.locator('user-query, div.user-query-container').all()]
        assistants = [a.inner_text().strip() for a in self.page.locator('message-content.model-response-text, model-response').all()]

        turns = []
        max_len = max(len(users), len(assistants))
        for i in range(max_len):
            u_text = users[i] if i < len(users) else ""
            a_text = assistants[i] if i < len(assistants) else ""
            turns.append({"turn": i + 1, "user": u_text, "assistant": a_text})

        out_p = Path(output_path)
        if out_p.suffix == ".md":
            md_lines = ["# Gemini Conversation Export\n"]
            for t in turns:
                md_lines.append(f"### User Turn {t['turn']}\n{t['user']}\n")
                md_lines.append(f"### Gemini Response\n{t['assistant']}\n---\n")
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
        stop_btn, _ = locators.find(self.page, GEMINI_SELECTORS["stop_button"], timeout_ms=1000, element_key="gemini_stop_button")
        if stop_btn and stop_btn.is_visible():
            stop_btn.click()
            return True
        return False
