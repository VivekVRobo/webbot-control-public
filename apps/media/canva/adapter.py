"""
Canva Production Automation Adapter
Provides full-capability browser automation for https://www.canva.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.media.canva.selectors import CANVA_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.canva")


class CanvaBot(BaseWebAppBot):
    """Production automation adapter for Canva."""

    app_id = "canva"
    app_name = "Canva"
    category = "media"
    default_url = "https://www.canva.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url or "/signup" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, CANVA_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="canva_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, CANVA_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="canva_auth_indicators")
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
            print("   Please sign in to Canva in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Canva session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Canva verified at {status.active_url}")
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

        if action in ("list_designs", "designs", "list"):
            return self._list_designs()

        elif action in ("search", "search_templates", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_designs(self) -> BotResult:
        """Lists recent user designs."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot list designs: Canva is not authenticated. Run 'python bot.py canva login' first.",
                action="list_designs",
            )

        card_els = self.page.locator('a[href*="/design/"]').all()
        designs = []
        for c in card_els[:15]:
            title = c.get_attribute("aria-label") or c.inner_text().strip().split("\n")[0]
            if title and title not in designs:
                designs.append(title)

        lines = [f"Found {len(designs)} recent Canva designs:"]
        for d in designs:
            lines.append(f"  🎨 {d}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"designs": designs},
            action="list_designs",
        )

    def _search(self, query: str) -> BotResult:
        """Searches templates or designs."""
        search_in, _ = locators.find(self.page, CANVA_SELECTORS["search_input"], timeout_ms=2000, element_key="canva_search_input")
        if not search_in:
            return BotResult(success=False, error="Could not locate search bar.", action="search")

        search_in.click()
        HumanMovement.type_text(search_in, query)
        self.page.keyboard.press("Enter")
        time.sleep(2.0)

        return BotResult(
            success=True,
            text=f"Searched Canva for '{query}' (URL: {self.page.url})",
            data={"url": self.page.url, "query": query},
            action="search",
        )
