"""
Pinterest Production Automation Adapter
Provides full-capability browser automation for https://www.pinterest.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.social.pinterest.selectors import PINTEREST_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.pinterest")


class PinterestBot(BaseWebAppBot):
    """Production automation adapter for Pinterest."""

    app_id = "pinterest"
    app_name = "Pinterest"
    category = "social"
    default_url = "https://www.pinterest.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, PINTEREST_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="pinterest_auth_indicators")
        has_user = auth_indicator is not None and auth_indicator.count() > 0

        # Pinterest is browsable publicly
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
            print("   Please sign in to Pinterest in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Pinterest session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Pinterest verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("search", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search(self, query: str) -> BotResult:
        """Searches ideas and pins on Pinterest."""
        url = f"https://www.pinterest.com/search/pins/?q={quote_plus(str(query))}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.5)

        pin_els = self.page.locator('div[data-test-id="pin"]').all()
        pins = []
        for p in pin_els[:12]:
            title = p.get_attribute("aria-label") or p.inner_text().strip().split("\n")[0]
            if title and title not in pins:
                pins.append(title)

        lines = [f"Found {len(pins)} Pinterest results for '{query}':"]
        for pn in pins:
            lines.append(f"  📌 {pn}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"pins": pins, "query": query},
            action="search",
        )
