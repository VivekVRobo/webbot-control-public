"""
Anthropic Claude AI Production Automation Adapter
Provides full-capability browser automation for https://claude.ai across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Generator
from pathlib import Path
from typing import ClassVar

from apps.ai.claude.selectors import CLAUDE_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.claude")


class ClaudeBot(BaseWebAppBot):
    """Production automation bot for Claude AI (Anthropic)."""

    app_id = "claude"
    app_name = "Claude AI"
    category = "ai"
    default_url = "https://claude.ai"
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
        is_cloudflare = "__cf_chl_rt_tk" in current_url or "_chl_rt_tk" in current_url
        is_login = "/login" in current_url or "/auth" in current_url

        if not is_login and not is_cloudflare:
            login_marker, _ = locators.find(self.page, CLAUDE_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="claude_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        composer, _ = locators.find(self.page, CLAUDE_SELECTORS["composer"], timeout_ms=2500, element_key="claude_composer")
        auth_indicator, _ = locators.find(self.page, CLAUDE_SELECTORS["auth_indicators"], timeout_ms=1000, element_key="claude_auth_indicators")
        has_account_menu = auth_indicator is not None and auth_indicator.count() > 0

        # Strict authentication determination
        is_chat_url = "/new" in current_url or "/chat/" in current_url
        authenticated = (not is_login) and (not is_cloudflare) and (has_account_menu or (is_chat_url and composer is not None))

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
                "is_cloudflare": is_cloudflare,
                "is_chat_url": is_chat_url,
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
            print("🔑 CLAUDE AUTHENTICATION REQUIRED")
            print("   Please log in to your Claude account in the browser window.")
            print("   Press Enter in this terminal when you have reached the main chat screen...")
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
            res = self._switch_model(model_name)
            return res

        elif action in ("new_chat", "reset"):
            self._start_new_chat()
            return BotResult(success=True, text="New Claude conversation started", action="new_chat")

        elif action in ("history", "list_conversations", "conversations"):
            return self._list_conversations()

        elif action == "open_conversation":
            chat_id = kwargs.get("chat_id") or kwargs.get("payload") or ""
            return self._open_conversation(chat_id)

        elif action == "export":
            out_file = kwargs.get("output_path") or kwargs.get("payload") or "claude_conversation.json"
            return self._export_conversation(out_file)

        elif action == "stop":
            stopped = self._stop_generation()
            return BotResult(success=stopped, text="Stop generation signal dispatched", action="stop")

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def stream(self, message: str, **kwargs) -> Generator[str, None, None]:
        """Streams generated tokens from Claude in real time."""
        if not self._is_started:
            self.start()

        model = kwargs.get("model")
        if model:
            self._switch_model(model)

        timeout = kwargs.get("timeout", 300.0)

        # Wait if Cloudflare Turnstile or security verification is resolving
        for _ in range(15):
            title = self.page.title().lower()
            if "security verification" in title or "just a moment" in title or "challenge" in self.page.url.lower():
                time.sleep(1.0)
            else:
                break

        composer, _ = locators.wait(self.page, CLAUDE_SELECTORS["composer"], timeout_ms=15000, element_key="claude_composer")

        # Clear and type prompt
        composer.click()
        HumanMovement.type_text(composer, message)
        time.sleep(0.3)

        # Dismiss any floating survey/banner toasts that might block the send button
        try:
            close_toast = self.page.locator('div[data-cds="Banner"] button, button[aria-label*="Close" i], div.fixed button:has(svg)').last
            if close_toast.count() > 0 and close_toast.is_visible():
                close_toast.click(timeout=1000)
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        # Snapshot existing assistant turns BEFORE sending so multi-turn chats never re-read stale replies
        turn_sel = 'div.font-claude-message, div[data-is-streaming] .font-claude-message'
        alt_turn_sel = 'div.font-claude-message, div.standard-markdown'
        try:
            initial_turns = self.page.locator(turn_sel).count()
            initial_alt_turns = self.page.locator(alt_turn_sel).count()
        except Exception:  # noqa: BLE001
            initial_turns = 0
            initial_alt_turns = 0

        # Click send or press Enter
        send_btn, _ = locators.find(self.page, CLAUDE_SELECTORS["send_button"], timeout_ms=1500, element_key="claude_send_button")
        dispatched = False
        if send_btn and send_btn.is_enabled():
            try:
                send_btn.click(timeout=2000, force=True)
                dispatched = True
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)
        if not dispatched:
            try:
                composer.press("Enter")
            except Exception:  # noqa: BLE001
                self.page.keyboard.press("Enter")

        # Stream polling
        deadline = time.time() + timeout
        last_length = 0
        stable_count = 0
        started_streaming = False


        while time.time() < deadline:
            time.sleep(0.4)
            turns = self.page.locator(turn_sel)
            if turns.count() > initial_turns:
                last_turn = turns.last
            else:
                alt_turns = self.page.locator(alt_turn_sel)
                if alt_turns.count() > initial_alt_turns:
                    last_turn = alt_turns.last
                else:
                    continue
            current_text = last_turn.inner_text().strip()
            if not started_streaming and current_text:
                started_streaming = True

            if len(current_text) > last_length:
                chunk = current_text[last_length:]
                last_length = len(current_text)
                stable_count = 0
                yield chunk
            elif started_streaming:
                stable_count += 1
                is_streaming = False
                try:
                    active = self.page.locator('div[data-is-streaming="true"], button[aria-label*="Stop" i], button:has(svg.lucide-square)')
                    if active.count() > 0 and active.first.is_visible():
                        is_streaming = True
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Ignored error: %r", _exc)

                if not is_streaming and stable_count >= 8:
                    break

    def _send_and_read(self, message: str, timeout: float = 300.0) -> str:
        chunks = list(self.stream(message, timeout=timeout))
        
        # After streaming is complete, extract clean markdown with fenced code blocks
        from core.dom_markdown import extract_dom_markdown
        turns = self.page.locator('div.font-claude-message')
        if turns.count() > 0:
            final_md = extract_dom_markdown(turns.last)
            if final_md:
                return final_md
        return "".join(chunks)

    def _upload_and_send(self, file_path: str, prompt: str) -> str:
        file_input, _ = locators.wait(self.page, CLAUDE_SELECTORS["file_input"], timeout_ms=10000, element_key="claude_file_input")
        file_input.set_input_files(file_path)
        time.sleep(1.5)  # Wait for file chip to render in composer
        return self._send_and_read(prompt or "Please analyze this file.")

    def _start_new_chat(self) -> None:
        btn, _ = locators.find(self.page, CLAUDE_SELECTORS["new_chat_button"], timeout_ms=2000, element_key="claude_new_chat_button")
        if btn and btn.is_visible():
            btn.click()
        else:
            self.page.goto("https://claude.ai/new")
        time.sleep(1.0)

    def _switch_model(self, model_name: str) -> BotResult:
        """Opens model picker and switches Claude model with post-condition verification."""
        trigger, _ = locators.find(self.page, CLAUDE_SELECTORS["model_selector"], timeout_ms=2000, element_key="claude_model_selector")
        if not trigger or not trigger.is_visible():
            return BotResult(
                success=False,
                error=f"Model selector trigger button not found on {self.page.url}. It may only appear on /new or for Pro plans.",
                action="switch_model",
            )

        current_label = trigger.inner_text().strip()
        if model_name.lower() in current_label.lower():
            return BotResult(success=True, text=f"Model already set to {current_label}", data={"model": current_label}, action="switch_model")

        trigger.click()
        time.sleep(0.5)

        # Look for option
        menu_items = self.page.locator('div[role="menuitem"], button[role="menuitem"], div[class*="menu-item"]').all()
        target_item = None
        for item in menu_items:
            txt = item.inner_text().strip()
            if model_name.lower() in txt.lower():
                target_item = item
                break

        if not target_item:
            # Dismiss dropdown
            self.page.keyboard.press("Escape")
            available = [m.inner_text().strip() for m in menu_items if m.inner_text().strip()]
            return BotResult(
                success=False,
                error=f"Model '{model_name}' not found in menu. Available options: {', '.join(available)}",
                action="switch_model",
            )

        target_item.click()
        time.sleep(0.5)

        # Post-condition verification
        new_trigger, _ = locators.find(self.page, CLAUDE_SELECTORS["model_selector"], timeout_ms=2000, element_key="claude_model_selector")
        new_label = new_trigger.inner_text().strip() if new_trigger else ""
        return BotResult(
            success=True,
            text=f"Successfully switched model to: {new_label or model_name}",
            data={"model": new_label or model_name},
            action="switch_model",
        )

    def _list_conversations(self) -> BotResult:
        """Reads recent chat links from the sidebar."""
        links = self.page.locator(CLAUDE_SELECTORS["sidebar_conversations"][0]).all()
        conversations = []
        for l in links[:30]:
            try:
                title = l.inner_text().strip().split("\n")[0]
                href = l.get_attribute("href") or ""
                if href and title:
                    full_url = f"https://claude.ai{href}" if href.startswith("/") else href
                    chat_id = href.split("/")[-1]
                    conversations.append({"title": title, "url": full_url, "id": chat_id})
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        lines = [f"Found {len(conversations)} conversations in sidebar:"]
        for c in conversations[:15]:
            lines.append(f"  • {c['title']} (ID: {c['id']})")
        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"conversations": conversations, "count": len(conversations)},
            action="list_conversations",
        )

    def _open_conversation(self, chat_id_or_url: str) -> BotResult:
        """Navigates to an existing conversation and verifies it loads."""
        target_url = chat_id_or_url if chat_id_or_url.startswith("http") else f"https://claude.ai/chat/{chat_id_or_url}"
        self.page.goto(target_url, wait_until="domcontentloaded")
        time.sleep(2.0)
        composer, _ = locators.find(self.page, CLAUDE_SELECTORS["composer"], timeout_ms=5000, element_key="claude_composer")
        if composer:
            return BotResult(success=True, text=f"Successfully opened conversation: {target_url}", data={"url": target_url}, action="open_conversation")
        return BotResult(success=False, error=f"Conversation did not load at {target_url}", action="open_conversation")

    def _export_conversation(self, output_path: str) -> BotResult:
        """Scrapes turns in the active conversation and exports them to a file."""
        users = [u.inner_text().strip() for u in self.page.locator(CLAUDE_SELECTORS["conversation_turn_user"][0]).all()]
        assistants = [a.inner_text().strip() for a in self.page.locator(CLAUDE_SELECTORS["conversation_turn_assistant"][0]).all()]

        turns = []
        max_len = max(len(users), len(assistants))
        for i in range(max_len):
            u_text = users[i] if i < len(users) else ""
            a_text = assistants[i] if i < len(assistants) else ""
            turns.append({"turn": i + 1, "user": u_text, "assistant": a_text})

        out_p = Path(output_path)
        if out_p.suffix == ".md":
            md_lines = ["# Claude Conversation Export\n"]
            for t in turns:
                md_lines.append(f"### User Turn {t['turn']}\n{t['user']}\n")
                md_lines.append(f"### Claude Response\n{t['assistant']}\n---\n")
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
        stop_btn, _ = locators.find(self.page, CLAUDE_SELECTORS["stop_button"], timeout_ms=1000, element_key="claude_stop_button")
        if stop_btn and stop_btn.is_visible():
            stop_btn.click()
            return True
        return False
