"""
Medium Production Automation Adapter
Provides full-capability browser automation for https://medium.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.knowledge.medium.selectors import MEDIUM_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.medium")


class MediumBot(BaseWebAppBot):
    """Production automation adapter for Medium."""

    app_id = "medium"
    app_name = "Medium"
    category = "knowledge"
    default_url = "https://medium.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, MEDIUM_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="medium_auth_indicators")
        has_user = auth_indicator is not None and auth_indicator.count() > 0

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
            print(f"🔑 {self.app_name} AUTHENTICATION (OPTIONAL)")
            print("   Please sign in to Medium in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Medium session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Medium verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("read_feed", "feed", "list"):
            return self._read_feed()

        elif action in ("search", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _read_feed(self) -> BotResult:
        """Reads story titles on home feed."""
        stories = []
        headings = self.page.locator("article h2, h2").all()
        for h in headings[:15]:
            txt = h.inner_text().strip()
            if txt and len(txt) > 5 and txt not in stories:
                stories.append(txt)

        lines = [f"Found {len(stories)} stories on Medium:"]
        for s in stories:
            lines.append(f"  📖 {s}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"stories": stories},
            action="read_feed",
        )

    def _search(self, query: str) -> BotResult:
        """Searches stories on Medium."""
        url = f"https://medium.com/search?q={quote_plus(str(query))}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.0)
        return self._read_feed()
