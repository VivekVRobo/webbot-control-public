"""
Render Production Automation Adapter
Provides full-capability browser automation for https://dashboard.render.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.developer.render.selectors import RENDER_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.render")


class RenderBot(BaseWebAppBot):
    """Production automation adapter for Render."""

    app_id = "render"
    app_name = "Render"
    category = "developer"
    default_url = "https://dashboard.render.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url or "/register" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, RENDER_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="render_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, RENDER_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="render_auth_indicators")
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
            print("   Please sign in to Render in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Render session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Render verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("list_services", "services", "list"):
            return self._list_services()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_services(self) -> BotResult:
        """Lists active services/databases on Render."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot list services: Render is not authenticated. Run 'python bot.py render login' first.",
                action="list_services",
            )

        serv_els = self.page.locator('div[data-testid="service-row"], a[href*="/web/"], a[href*="/srv-"]').all()
        services = []
        for s in serv_els[:15]:
            txt = s.inner_text().strip().split("\n")[0]
            if txt and txt not in services:
                services.append(txt)

        lines = [f"Found {len(services)} Render services:"]
        for sv in services:
            lines.append(f"  ⚡ {sv}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"services": services},
            action="list_services",
        )
