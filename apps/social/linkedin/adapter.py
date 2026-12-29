"""
LinkedIn Production Automation Adapter
Provides full-capability browser automation for https://www.linkedin.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.social.linkedin.selectors import LINKEDIN_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.linkedin")


class LinkedInBot(BaseWebAppBot):
    """Production automation adapter for LinkedIn."""

    app_id = "linkedin"
    app_name = "LinkedIn"
    category = "social"
    default_url = "https://www.linkedin.com/feed/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url or "/signup" in current_url or "guest" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, LINKEDIN_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="linkedin_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, LINKEDIN_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="linkedin_auth_indicators")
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
            print("   Please sign in to LinkedIn in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying LinkedIn session readiness...")
            for _ in range(20):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ LinkedIn verified at {status.active_url}")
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

        if action in ("create_post", "post", "share"):
            text = kwargs.get("text") or kwargs.get("payload") or kwargs.get("message") or ""
            return self._create_post(text)

        elif action in ("read_feed", "feed", "posts"):
            limit = int(kwargs.get("limit") or 10)
            return self._read_feed(limit)

        elif action in ("search", "search_people", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _create_post(self, text: str) -> BotResult:
        """Publishes a post on LinkedIn feed."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot post: LinkedIn is not authenticated. Run 'python bot.py linkedin login' first.",
                action="create_post",
            )

        if not text:
            return BotResult(success=False, error="Post text cannot be empty.", action="create_post")

        start_btn, _ = locators.find(self.page, LINKEDIN_SELECTORS["start_post_button"], timeout_ms=3000, element_key="linkedin_start_post_button")
        if not start_btn:
            return BotResult(success=False, error="Could not locate 'Start a post' button.", action="create_post")

        start_btn.click()
        time.sleep(1.0)

        editor, _ = locators.find(self.page, LINKEDIN_SELECTORS["post_editor"], timeout_ms=3000, element_key="linkedin_post_editor")
        if not editor:
            return BotResult(success=False, error="Could not locate post editor dialog.", action="create_post")

        editor.click()
        HumanMovement.type_text(editor, text)
        time.sleep(0.5)

        submit_btn, _ = locators.find(self.page, LINKEDIN_SELECTORS["post_submit"], timeout_ms=2000, element_key="linkedin_post_submit")
        if not submit_btn:
            return BotResult(success=False, error="Could not locate Post submit button.", action="create_post")

        submit_btn.click()
        time.sleep(2.0)

        return BotResult(
            success=True,
            text=f"✅ Published LinkedIn post: '{text[:60]}...'",
            data={"text": text},
            action="create_post",
        )

    def _read_feed(self, limit: int = 10) -> BotResult:
        """Reads recent feed updates."""
        post_els = self.page.locator('div.feed-shared-update-v2').all()
        posts = []
        for p in post_els[:limit]:
            try:
                author_el = p.locator('span.update-components-actor__name').first
                author = author_el.inner_text().strip() if author_el.count() > 0 else "Author"
                text_el = p.locator('div.feed-shared-update-v2__description').first
                content = text_el.inner_text().strip() if text_el.count() > 0 else ""
                if content:
                    posts.append({"author": author, "text": content[:120]})
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        lines = [f"Found {len(posts)} LinkedIn feed posts:"]
        for po in posts:
            lines.append(f"  • [{po['author']}] {po['text']}...")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"posts": posts},
            action="read_feed",
        )

    def _search(self, query: str) -> BotResult:
        """Searches LinkedIn."""
        search_in, _ = locators.find(self.page, LINKEDIN_SELECTORS["search_input"], timeout_ms=2000, element_key="linkedin_search_input")
        if not search_in:
            return BotResult(success=False, error="Could not find search input.", action="search")

        search_in.click()
        HumanMovement.type_text(search_in, query)
        self.page.keyboard.press("Enter")
        time.sleep(2.5)

        return BotResult(
            success=True,
            text=f"Searched LinkedIn for '{query}' (URL: {self.page.url})",
            data={"url": self.page.url, "query": query},
            action="search",
        )
