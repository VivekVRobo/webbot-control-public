"""
Perplexity AI Production Automation Adapter
Provides full-capability browser automation for https://perplexity.ai across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Generator
from pathlib import Path
from typing import ClassVar

from apps.ai.perplexity.selectors import SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.perplexity")


class PerplexityBot(BaseWebAppBot):
    """Production automation adapter for Perplexity AI."""

    app_id = "perplexity"
    app_name = "Perplexity AI"
    category = "ai"
    default_url = "https://perplexity.ai"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.CHAT,
        BotCapability.STREAM,
        BotCapability.WEB_SEARCH,
        BotCapability.CONVERSATION_MANAGEMENT,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url

        # 1. Cloudflare challenge detection
        is_cloudflare = "__cf_chl_rt_tk" in current_url or "_chl_rt_tk" in current_url

        # 2. Explicit login page detection
        is_login = "/login" in current_url or "/signup" in current_url or "/auth" in current_url

        if not is_login and not is_cloudflare:
            login_marker, _ = locators.find(self.page, SELECTORS["login_screen_markers"], timeout_ms=800, element_key="perplexity_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        # 3. Composer detection (page is functional)
        composer, _ = locators.find(self.page, SELECTORS["composer"], timeout_ms=2000, element_key="perplexity_composer")

        # 4. Account menu detection (proves ACTUAL login, not guest)
        auth_indicator, _ = locators.find(self.page, SELECTORS["auth_indicators"], timeout_ms=1000, element_key="perplexity_auth_indicators")
        has_account_menu = auth_indicator is not None and auth_indicator.count() > 0

        # HONEST DECISION: authenticated ONLY if account menu is visible
        authenticated = (not is_login) and (not is_cloudflare) and has_account_menu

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
                extra = ""
                if final_status.details.get("is_cloudflare"):
                    extra = " (Cloudflare challenge detected — try visible mode)"
                elif final_status.details.get("is_guest_mode"):
                    extra = " (Guest mode — not logged in)"
                print(f"⚠️ Verification failed: url='{final_status.active_url}', "
                      f"composer_ready={final_status.details.get('composer_available')}{extra}")
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action == "send":
            msg = kwargs.get("message") or kwargs.get("prompt") or kwargs.get("payload") or ""
            focus = kwargs.get("focus")
            timeout = kwargs.get("timeout", 300.0)
            if focus:
                self._set_focus(focus)
            text_out = self._send_and_read(msg, timeout=timeout)
            return BotResult(success=True, text=text_out, action="send")

        elif action in ("set_focus", "focus"):
            mode = kwargs.get("mode") or kwargs.get("payload") or ""
            return self._set_focus(mode)

        elif action in ("new_chat", "new_thread", "reset"):
            self._start_new_thread()
            return BotResult(success=True, text="New Perplexity thread started", action="new_chat")

        elif action in ("history", "list_conversations", "conversations"):
            return self._list_conversations()

        elif action == "open_conversation":
            thread_id = kwargs.get("thread_id") or kwargs.get("payload") or ""
            return self._open_conversation(thread_id)

        elif action == "export":
            out_file = kwargs.get("output_path") or kwargs.get("payload") or "perplexity_thread.json"
            return self._export_conversation(out_file)

        elif action == "stop":
            stopped = self._stop_generation()
            return BotResult(success=stopped, text="Stop search signal dispatched", action="stop")

        raise NotImplementedError(f"Action '{action}' not supported by {self.app_name}")

    def stream(self, message: str, **kwargs) -> Generator[str, None, None]:
        """Streams answers and citations from Perplexity in real time."""
        if not self._is_started:
            self.start()

        focus = kwargs.get("focus")
        if focus:
            self._set_focus(focus)

        timeout = kwargs.get("timeout", 300.0)
        composer, _ = locators.wait(self.page, SELECTORS["composer"], timeout_ms=10000, element_key="perplexity_composer")
        composer.click()
        HumanMovement.type_text(composer, message)
        time.sleep(0.3)

        send_btn, _ = locators.find(self.page, SELECTORS["send_button"], timeout_ms=1500, element_key="perplexity_send_button")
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
            resp, _ = locators.find(self.page, SELECTORS["response_container"], timeout_ms=500, element_key="perplexity_response_container")
            if not resp:
                continue

            current_text = resp.inner_text().strip()
            if not started_streaming and current_text:
                started_streaming = True

            if len(current_text) > last_length:
                chunk = current_text[last_length:]
                last_length = len(current_text)
                stable_count = 0
                yield chunk
            elif started_streaming:
                stable_count += 1
                stop_btn, _ = locators.find(self.page, SELECTORS["stop_button"], timeout_ms=300, element_key="perplexity_stop_button")
                if not stop_btn and stable_count >= 3:
                    break

    def _send_and_read(self, message: str, timeout: float = 300.0) -> str:
        chunks = list(self.stream(message, timeout=timeout))
        return "".join(chunks)

    def _set_focus(self, mode: str) -> BotResult:
        """Sets Perplexity focus mode (Web, Academic, Writing, YouTube, Reddit, etc.)."""
        focus_btn, _ = locators.find(self.page, SELECTORS["focus_button"], timeout_ms=2000, element_key="perplexity_focus_button")
        if not focus_btn or not focus_btn.is_visible():
            return BotResult(
                success=False,
                error="Focus button not available on the current Perplexity screen.",
                action="set_focus",
            )

        focus_btn.click()
        time.sleep(0.5)

        options = self.page.locator('div[role="menuitem"], div[role="option"], button[role="menuitem"]').all()
        target = None
        for opt in options:
            txt = opt.inner_text().strip()
            if mode.lower() in txt.lower():
                target = opt
                break

        if not target:
            self.page.keyboard.press("Escape")
            available = [o.inner_text().strip().split("\n")[0] for o in options if o.inner_text().strip()]
            return BotResult(
                success=False,
                error=f"Focus mode '{mode}' not found. Available: {', '.join(available)}",
                action="set_focus",
            )

        target.click()
        time.sleep(0.5)
        return BotResult(success=True, text=f"Set Perplexity focus mode to: {mode}", data={"focus": mode}, action="set_focus")

    def _start_new_thread(self) -> None:
        btn, _ = locators.find(self.page, SELECTORS["new_chat_button"], timeout_ms=2000, element_key="perplexity_new_chat_button")
        if btn and btn.is_visible():
            btn.click()
        else:
            self.page.goto("https://perplexity.ai")
        time.sleep(1.0)

    def _list_conversations(self) -> BotResult:
        """Lists recent search threads from the sidebar."""
        links = self.page.locator('a[href*="/search/"], nav a[href*="/search/"]').all()
        threads = []
        for l in links[:30]:
            try:
                title = l.inner_text().strip()
                href = l.get_attribute("href") or ""
                if title and href:
                    full_url = f"https://perplexity.ai{href}" if href.startswith("/") else href
                    tid = href.split("/")[-1]
                    threads.append({"title": title, "url": full_url, "id": tid})
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        lines = [f"Found {len(threads)} threads in Perplexity sidebar:"]
        for t in threads[:15]:
            lines.append(f"  • {t['title']} (ID: {t['id']})")
        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"conversations": threads, "count": len(threads)},
            action="list_conversations",
        )

    def _open_conversation(self, thread_id_or_url: str) -> BotResult:
        """Opens a Perplexity thread by ID or URL."""
        target_url = thread_id_or_url if thread_id_or_url.startswith("http") else f"https://perplexity.ai/search/{thread_id_or_url}"
        self.page.goto(target_url, wait_until="domcontentloaded")
        time.sleep(2.0)
        resp, _ = locators.find(self.page, SELECTORS["response_container"], timeout_ms=5000, element_key="perplexity_response_container")
        if resp:
            return BotResult(success=True, text=f"Opened thread: {target_url}", data={"url": target_url}, action="open_conversation")
        return BotResult(success=False, error=f"Thread failed to load at {target_url}", action="open_conversation")

    def _export_conversation(self, output_path: str) -> BotResult:
        """Exports the current thread text and source links."""
        resp, _ = locators.find(self.page, SELECTORS["response_container"], timeout_ms=3000, element_key="perplexity_response_container")
        text_content = resp.inner_text().strip() if resp else ""

        # Extract citation links
        sources = []
        for s in self.page.locator('a[target="_blank"][href^="http"]').all():
            href = s.get_attribute("href") or ""
            txt = s.inner_text().strip()
            if href and "perplexity.ai" not in href:
                sources.append({"title": txt, "url": href})

        out_p = Path(output_path)
        payload = {
            "url": self.page.url,
            "answer": text_content,
            "sources": sources,
        }

        if out_p.suffix == ".md":
            md = [f"# Perplexity Answer\nURL: {self.page.url}\n\n", text_content, "\n\n### Sources\n"]
            for src in sources:
                md.append(f"- [{src['title'] or src['url']}]({src['url']})\n")
            out_p.write_text("".join(md), encoding="utf-8")
        else:
            out_p.write_text(json.dumps(payload, indent=2), encoding="utf-8")

        return BotResult(
            success=True,
            text=f"Exported thread to {output_path} with {len(sources)} sources",
            data={"file": str(out_p.resolve()), "sources_count": len(sources)},
            action="export",
        )

    def _stop_generation(self) -> bool:
        stop_btn, _ = locators.find(self.page, SELECTORS["stop_button"], timeout_ms=1000, element_key="perplexity_stop_button")
        if stop_btn and stop_btn.is_visible():
            stop_btn.click()
            return True
        return False
