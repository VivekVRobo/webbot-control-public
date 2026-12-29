"""
Airtable Production Automation Adapter
Provides full-capability browser automation for https://airtable.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.productivity.airtable.selectors import AIRTABLE_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.airtable")


class AirtableBot(BaseWebAppBot):
    """Production automation adapter for Airtable."""

    app_id = "airtable"
    app_name = "Airtable"
    category = "productivity"
    default_url = "https://airtable.com/"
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
            login_marker, _ = locators.find(self.page, AIRTABLE_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="airtable_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, AIRTABLE_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="airtable_auth_indicators")
        has_user = auth_indicator is not None and auth_indicator.count() > 0

        authenticated = (not is_login) and has_user

        return HealthStatus(
            ok=authenticated,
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
            print("   Please sign in to Airtable in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Airtable session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Airtable verified at {status.active_url}")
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

        if action in ("list_bases", "bases", "list"):
            return self._list_bases()

        elif action in ("search_bases", "search"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_bases(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_bases(self) -> BotResult:
        """Lists Airtable bases visible on home."""
        base_els = self.page.locator('a[href*="/app"]').all()
        bases = []
        for b in base_els[:20]:
            name = b.inner_text().strip().split("\n")[0]
            href = b.get_attribute("href") or ""
            if name and name not in [x["name"] for x in bases]:
                bases.append({"name": name, "url": f"https://airtable.com{href}" if href.startswith("/") else href})

        lines = [f"Found {len(bases)} Airtable bases:"]
        for bs in bases:
            lines.append(f"  📁 {bs['name']}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"bases": bases},
            action="list_bases",
        )

    def _search_bases(self, query: str) -> BotResult:
        """Searches bases."""
        search_in, _ = locators.find(self.page, AIRTABLE_SELECTORS["search_input"], timeout_ms=2000, element_key="airtable_search_input")
        if not search_in:
            return BotResult(success=False, error="Could not locate Airtable search input.", action="search_bases")

        search_in.click()
        HumanMovement.type_text(search_in, query)
        self.page.keyboard.press("Enter")
        time.sleep(1.5)

        return self._list_bases()
