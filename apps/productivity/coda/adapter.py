"""
Coda Production Automation Adapter
Provides full-capability browser automation for https://coda.io across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.productivity.coda.selectors import CODA_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.coda")


class CodaBot(BaseWebAppBot):
    """Production automation adapter for Coda."""

    app_id = "coda"
    app_name = "Coda"
    category = "productivity"
    default_url = "https://coda.io/docs"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url or "/welcome" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, CODA_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="coda_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, CODA_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="coda_auth_indicators")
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
            print("   Please sign in to Coda in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Coda session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Coda verified at {status.active_url}")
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

        if action in ("list_docs", "docs", "list"):
            return self._list_docs()

        elif action in ("search_docs", "search"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_docs(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_docs(self) -> BotResult:
        """Lists docs from Coda workspace."""
        doc_els = self.page.locator('a[href*="/d/"]').all()
        docs = []
        for d in doc_els[:20]:
            name = d.inner_text().strip().split("\n")[0]
            href = d.get_attribute("href") or ""
            if name and name not in [x["name"] for x in docs]:
                docs.append({"name": name, "url": f"https://coda.io{href}" if href.startswith("/") else href})

        lines = [f"Found {len(docs)} Coda docs:"]
        for dc in docs:
            lines.append(f"  📄 {dc['name']}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"docs": docs},
            action="list_docs",
        )

    def _search_docs(self, query: str) -> BotResult:
        """Searches docs."""
        search_in, _ = locators.find(self.page, CODA_SELECTORS["search_input"], timeout_ms=2000, element_key="coda_search_input")
        if not search_in:
            return BotResult(success=False, error="Could not locate Coda search bar.", action="search_docs")

        search_in.click()
        HumanMovement.type_text(search_in, query)
        self.page.keyboard.press("Enter")
        time.sleep(1.5)

        return self._list_docs()
