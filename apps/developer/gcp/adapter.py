"""
Google Cloud Console Production Automation Adapter
Provides full-capability browser automation for https://console.cloud.google.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.developer.gcp.selectors import GCP_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.gcp")


class GCPBot(BaseWebAppBot):
    """Production automation adapter for Google Cloud Console."""

    app_id = "gcp"
    app_name = "Google Cloud Console"
    category = "developer"
    default_url = "https://console.cloud.google.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "accounts.google.com" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, GCP_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="gcp_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, GCP_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="gcp_auth_indicators")
        has_nav = auth_indicator is not None and auth_indicator.count() > 0

        authenticated = (not is_login) and has_nav and ("cloud.google.com" in current_url)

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
            print("   Please sign in to Google Cloud Console in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying GCP session readiness...")
            for _ in range(20):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ GCP verified at {status.active_url}")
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
        """Searches resources and products in GCP Console."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot search GCP: Console is not authenticated. Run 'python bot.py gcp login' first.",
                action="search",
            )

        search_in, _ = locators.find(self.page, GCP_SELECTORS["search_input"], timeout_ms=3000, element_key="gcp_search_input")
        if not search_in:
            return BotResult(success=False, error="Could not locate GCP search bar.", action="search")

        search_in.click()
        HumanMovement.type_text(search_in, query)
        time.sleep(1.5)

        results = self.page.locator('div.cfc-search-result, a.cfc-search-result-item').all()
        items = []
        for r in results[:10]:
            txt = r.inner_text().strip().split("\n")[0]
            if txt and txt not in items:
                items.append(txt)

        lines = [f"Found {len(items)} GCP resources for '{query}':"]
        for it in items:
            lines.append(f"  ☁️ {it}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"resources": items, "query": query},
            action="search",
        )
