"""
Supabase Production Automation Adapter
Provides full-capability browser automation for https://supabase.com/dashboard across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.developer.supabase.selectors import SUPABASE_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.supabase")


class SupabaseBot(BaseWebAppBot):
    """Production automation adapter for Supabase."""

    app_id = "supabase"
    app_name = "Supabase"
    category = "developer"
    default_url = "https://supabase.com/dashboard/projects"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/sign-in" in current_url or "/sign-up" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, SUPABASE_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="supabase_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, SUPABASE_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="supabase_auth_indicators")
        has_dash = auth_indicator is not None and auth_indicator.count() > 0

        authenticated = (not is_login) and has_dash

        return HealthStatus(
            ok=authenticated,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_dash": has_dash,
                "is_login_page": is_login,
                "is_guest_mode": (not is_login) and (not has_dash),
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
            print("   Please sign in to Supabase in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Supabase session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Supabase verified at {status.active_url}")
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

        if action in ("list_projects", "projects", "list"):
            return self._list_projects()

        elif action in ("search_projects", "search"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_projects(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_projects(self) -> BotResult:
        """Lists projects in Supabase dashboard."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot list projects: Supabase is not authenticated. Run 'python bot.py supabase login' first.",
                action="list_projects",
            )

        proj_els = self.page.locator('a[href*="/project/"]').all()
        projects = []
        for p in proj_els[:20]:
            name = p.inner_text().strip().split("\n")[0]
            if name and name not in [x["name"] for x in projects]:
                href = p.get_attribute("href") or ""
                projects.append({"name": name, "url": f"https://supabase.com{href}" if href.startswith("/") else href})

        lines = [f"Found {len(projects)} Supabase projects:"]
        for pj in projects:
            lines.append(f"  ⚡ {pj['name']}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"projects": projects},
            action="list_projects",
        )

    def _search_projects(self, query: str) -> BotResult:
        """Searches Supabase projects."""
        search_in, _ = locators.find(self.page, SUPABASE_SELECTORS["search_input"], timeout_ms=2000, element_key="supabase_search_input")
        if not search_in:
            return BotResult(success=False, error="Could not locate search bar.", action="search_projects")

        search_in.click()
        HumanMovement.type_text(search_in, query)
        time.sleep(1.5)

        return self._list_projects()
