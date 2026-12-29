"""
Behance Production Automation Adapter
Provides full-capability browser automation for https://www.behance.net across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.media.behance.selectors import BEHANCE_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.behance")


class BehanceBot(BaseWebAppBot):
    """Production automation adapter for Behance."""

    app_id = "behance"
    app_name = "Behance"
    category = "media"
    default_url = "https://www.behance.net/search/projects"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, BEHANCE_SELECTORS["auth_indicators"], timeout_ms=1000, element_key="behance_auth_indicators")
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
            print(f"🔑 {self.app_name} AUTHENTICATION REQUIRED")
            print("   Please sign in to Behance in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Behance session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Behance verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("search_projects", "search", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_projects(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search_projects(self, query: str) -> BotResult:
        """Searches creative projects on Behance."""
        url = f"https://www.behance.net/search/projects?search={quote_plus(str(query))}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.5)

        proj_els = self.page.locator('div.ProjectCoverContent-root-s7z, a[href*="/gallery/"]').all()
        projects = []
        for p in proj_els[:10]:
            txt = p.inner_text().strip().split("\n")[0]
            if txt and len(txt) > 2 and txt not in projects:
                projects.append(txt)

        lines = [f"Found {len(projects)} Behance projects for '{query}':"]
        for pj in projects:
            lines.append(f"  🎨 {pj}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"projects": projects, "query": query},
            action="search_projects",
        )
