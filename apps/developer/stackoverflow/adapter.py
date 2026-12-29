"""
Stack Overflow Production Automation Adapter
Provides full-capability browser automation for https://stackoverflow.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.developer.stackoverflow.selectors import STACKOVERFLOW_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.stackoverflow")


class StackOverflowBot(BaseWebAppBot):
    """Production automation adapter for Stack Overflow."""

    app_id = "stackoverflow"
    app_name = "Stack Overflow"
    category = "developer"
    default_url = "https://stackoverflow.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.CODE_SEARCH,
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/users/login" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, STACKOVERFLOW_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="stackoverflow_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, STACKOVERFLOW_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="stackoverflow_auth_indicators")
        has_user = auth_indicator is not None and auth_indicator.count() > 0

        # Stack Overflow is publicly searchable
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
            print("   Please sign in to Stack Overflow in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Stack Overflow session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Stack Overflow verified at {status.active_url}")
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

        if action in ("search", "search_questions", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_questions(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search_questions(self, query: str) -> BotResult:
        """Searches questions on Stack Overflow."""
        url = f"https://stackoverflow.com/search?q={quote_plus(str(query))}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.0)

        q_els = self.page.locator('div.s-post-summary h3 a, a.question-hyperlink').all()
        questions = []
        for q in q_els[:15]:
            title = q.inner_text().strip()
            href = q.get_attribute("href") or ""
            if title and title not in [x["title"] for x in questions]:
                questions.append({"title": title, "url": f"https://stackoverflow.com{href}" if href.startswith("/") else href})

        lines = [f"Found {len(questions)} Stack Overflow questions for '{query}':"]
        for qu in questions:
            lines.append(f"  ❓ {qu['title']}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"questions": questions, "query": query},
            action="search_questions",
        )
