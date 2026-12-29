"""
Zoom Web Production Automation Adapter
Provides full-capability browser automation for https://zoom.us across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.communication.zoom.selectors import ZOOM_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.zoom")


class ZoomBot(BaseWebAppBot):
    """Production automation adapter for Zoom Web."""

    app_id = "zoom"
    app_name = "Zoom Web"
    category = "communication"
    default_url = "https://zoom.us/meeting"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/signin" in current_url or "/login" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, ZOOM_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="zoom_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, ZOOM_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="zoom_auth_indicators")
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
            print("   Please sign in to Zoom in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Zoom session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Zoom verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("list_meetings", "meetings", "list"):
            return self._list_meetings()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_meetings(self) -> BotResult:
        """Lists scheduled Zoom meetings."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot list meetings: Zoom is not authenticated. Run 'python bot.py zoom login' first.",
                action="list_meetings",
            )

        meeting_els = self.page.locator('tr.meeting-record, div.meeting-item, a[href*="/meeting/detail"]').all()
        meetings = []
        for m in meeting_els[:15]:
            txt = m.inner_text().strip().split("\n")[0]
            if txt and txt not in meetings:
                meetings.append(txt)

        lines = [f"Found {len(meetings)} Zoom meetings:"]
        for mt in meetings:
            lines.append(f"  📹 {mt}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"meetings": meetings},
            action="list_meetings",
        )
