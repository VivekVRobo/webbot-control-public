"""
Basecamp Production Automation Adapter
Provides full-capability browser automation for https://launchpad.37signals.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.productivity.basecamp.selectors import BASECAMP_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.basecamp")


class BasecampBot(BaseWebAppBot):
    """Production automation adapter for Basecamp."""

    app_id = "basecamp"
    app_name = "Basecamp"
    category = "productivity"
    default_url = "https://launchpad.37signals.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/signin" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, BASECAMP_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="basecamp_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, BASECAMP_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="basecamp_auth_indicators")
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
            print("   Please sign in to Basecamp in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Basecamp session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Basecamp verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("list_projects", "projects", "list"):
            return self._list_projects()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_projects(self) -> BotResult:
        """Lists projects on Basecamp."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot list projects: Basecamp is not authenticated. Run 'python bot.py basecamp login' first.",
                action="list_projects",
            )

        proj_els = self.page.locator('a[data-bridge-title], div.project-card, a[href*="/projects/"]').all()
        projects = []
        for p in proj_els[:15]:
            txt = p.inner_text().strip().split("\n")[0]
            if txt and txt not in projects:
                projects.append(txt)

        lines = [f"Found {len(projects)} Basecamp projects:"]
        for pj in projects:
            lines.append(f"  🏕️ {pj}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"projects": projects},
            action="list_projects",
        )
