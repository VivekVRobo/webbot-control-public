"""
Postman Web Production Automation Adapter
Provides full-capability browser automation for https://go.postman.co across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.developer.postman.selectors import POSTMAN_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.postman")


class PostmanBot(BaseWebAppBot):
    """Production automation adapter for Postman Web."""

    app_id = "postman"
    app_name = "Postman Web"
    category = "developer"
    default_url = "https://go.postman.co/home"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url or "/sign-in" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, POSTMAN_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="postman_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, POSTMAN_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="postman_auth_indicators")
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
            print("   Please sign in to Postman in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Postman session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Postman verified at {status.active_url}")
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

        if action in ("list_workspaces", "workspaces", "list"):
            return self._list_workspaces()

        elif action in ("search", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_workspaces(self) -> BotResult:
        """Lists workspaces in Postman."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot list workspaces: Postman is not authenticated. Run 'python bot.py postman login' first.",
                action="list_workspaces",
            )

        ws_els = self.page.locator('a[href*="/workspace/"]').all()
        workspaces = []
        for w in ws_els[:15]:
            title = w.inner_text().strip().split("\n")[0]
            if title and title not in [x["name"] for x in workspaces]:
                href = w.get_attribute("href") or ""
                workspaces.append({"name": title, "url": f"https://go.postman.co{href}" if href.startswith("/") else href})

        lines = [f"Found {len(workspaces)} Postman workspaces:"]
        for ws in workspaces:
            lines.append(f"  🚀 {ws['name']}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"workspaces": workspaces},
            action="list_workspaces",
        )

    def _search(self, query: str) -> BotResult:
        """Searches Postman."""
        search_in, _ = locators.find(self.page, POSTMAN_SELECTORS["search_input"], timeout_ms=2000, element_key="postman_search_input")
        if not search_in:
            return BotResult(success=False, error="Could not locate search bar.", action="search")

        search_in.click()
        HumanMovement.type_text(search_in, query)
        self.page.keyboard.press("Enter")
        time.sleep(2.0)

        return BotResult(
            success=True,
            text=f"Searched Postman for '{query}' (URL: {self.page.url})",
            data={"url": self.page.url, "query": query},
            action="search",
        )
