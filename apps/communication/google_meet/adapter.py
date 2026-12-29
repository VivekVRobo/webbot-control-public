"""
Google Meet Production Automation Adapter
Provides full-capability browser automation for https://meet.google.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.communication.google_meet.selectors import MEET_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.google_meet")


class GoogleMeetBot(BaseWebAppBot):
    """Production automation adapter for Google Meet."""

    app_id = "google_meet"
    app_name = "Google Meet"
    category = "communication"
    default_url = "https://meet.google.com/"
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
            login_marker, _ = locators.find(self.page, MEET_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="google_meet_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, MEET_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="google_meet_auth_indicators")
        has_acc = auth_indicator is not None and auth_indicator.count() > 0

        authenticated = (not is_login) and has_acc and ("meet.google.com" in current_url)

        return HealthStatus(
            ok=authenticated,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_account": has_acc,
                "is_login_page": is_login,
                "is_guest_mode": (not is_login) and (not has_acc),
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
            print("   Please sign in to Google Meet in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Google Meet session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Google Meet verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("create_meeting", "new_meeting", "create"):
            return self._create_instant_meeting()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _create_instant_meeting(self) -> BotResult:
        """Initiates an instant Google Meet."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot start meeting: Google Meet is not authenticated. Run 'python bot.py google_meet login' first.",
                action="create_meeting",
            )

        btn, _ = locators.find(self.page, MEET_SELECTORS["new_meeting_button"], timeout_ms=3000, element_key="google_meet_new_meeting_button")
        if not btn:
            return BotResult(success=False, error="Could not locate 'New meeting' button.", action="create_meeting")

        btn.click()
        time.sleep(1.0)

        instant_opt = self.page.locator('li[role="menuitem"]:has-text("Start an instant meeting"), div:has-text("Start an instant meeting")').first
        if instant_opt.count() > 0:
            instant_opt.click()
            time.sleep(3.0)

        meeting_url = self.page.url
        return BotResult(
            success=True,
            text=f"Started instant Google Meet: {meeting_url}",
            data={"url": meeting_url},
            action="create_meeting",
        )
