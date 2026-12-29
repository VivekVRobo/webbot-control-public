"""
Khan Academy Production Automation Adapter
Provides full-capability browser automation for https://www.khanacademy.org across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.education.khan_academy.selectors import KHAN_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.khan_academy")


class KhanAcademyBot(BaseWebAppBot):
    """Production automation adapter for Khan Academy."""

    app_id = "khan_academy"
    app_name = "Khan Academy"
    category = "education"
    default_url = "https://www.khanacademy.org/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, KHAN_SELECTORS["auth_indicators"], timeout_ms=1000, element_key="khan_academy_auth_indicators")
        has_user = auth_indicator is not None and auth_indicator.count() > 0

        # Khan Academy lessons are free and public
        return HealthStatus(
            ok=True,
            browser_alive=True,
            authenticated=has_user,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_user": has_user,
                "is_guest_mode": not has_user,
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
            print("   Please sign in to Khan Academy in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Khan Academy session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Khan Academy verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("search", "courses", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search(self, query: str) -> BotResult:
        """Searches lessons on Khan Academy."""
        url = f"https://www.khanacademy.org/search?page_search_query={quote_plus(str(query))}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.5)

        topic_els = self.page.locator(
            'a[data-test-id="topic-item"], div.gsc-webResult h2 a, '
            'a[href*="/math/"], a[href*="/science/"], a[href*="/computing/"], a[href*="/v/"]'
        ).all()
        topics = []
        for t in topic_els[:25]:
            txt = " ".join(t.inner_text().strip().split())
            if txt and len(txt) > 5 and txt.lower() not in ("donate", "math", "science") and txt not in topics:
                topics.append(txt[:90])
                if len(topics) >= 10:
                    break

        lines = [f"Found {len(topics)} Khan Academy lessons for '{query}':"]
        for tp in topics:
            lines.append(f"  📚 {tp}")

        if not topics:
            from core.policy.challenge_detector import detect_page_challenge
            ch = detect_page_challenge(self.page)
            err = ch.reason if ch.detected else f"No Khan Academy lessons extracted (title: {self.page.title()!r})"
            return BotResult(success=False, text="\n".join(lines), data={"topics": [], "query": query}, error=err, action="search")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"topics": topics, "query": query},
            action="search",
        )
