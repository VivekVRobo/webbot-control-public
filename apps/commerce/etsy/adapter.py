"""
Etsy Production Automation Adapter
Provides full-capability browser automation for https://www.etsy.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.commerce.etsy.selectors import ETSY_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.etsy")


class EtsyBot(BaseWebAppBot):
    """Production automation adapter for Etsy."""

    app_id = "etsy"
    app_name = "Etsy"
    category = "commerce"
    default_url = "https://www.etsy.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, ETSY_SELECTORS["auth_indicators"], timeout_ms=1000, element_key="etsy_auth_indicators")
        has_user = auth_indicator is not None and auth_indicator.count() > 0

        # Etsy products are publicly searchable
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
            print("   Please sign in to Etsy in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Etsy session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Etsy verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("search_products", "search", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_products(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search_products(self, query: str) -> BotResult:
        """Searches products on Etsy."""
        url = f"https://www.etsy.com/search?q={quote_plus(str(query))}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.5)

        items = []
        item_els = self.page.locator('h3.v2-listing-card__title, div.v2-listing-card').all()
        for it in item_els[:10]:
            txt = it.inner_text().strip().split("\n")[0]
            if txt and len(txt) > 3 and txt not in items:
                items.append(txt)

        lines = [f"Found {len(items)} Etsy products for '{query}':"]
        for i in items:
            lines.append(f"  🎨 {i}")

        if not items:
            from core.policy.challenge_detector import detect_page_challenge
            ch = detect_page_challenge(self.page)
            err = ch.reason if ch.detected else f"No Etsy products extracted (page title: {self.page.title()!r})"
            return BotResult(success=False, text="\n".join(lines), data={"products": [], "query": query}, error=err, action="search_products")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"products": items, "query": query},
            action="search_products",
        )
