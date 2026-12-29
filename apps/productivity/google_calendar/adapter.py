"""
Google Calendar Production Automation Adapter
Provides full-capability browser automation for https://calendar.google.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.productivity.google_calendar.selectors import CALENDAR_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.google_calendar")


class GoogleCalendarBot(BaseWebAppBot):
    """Production automation adapter for Google Calendar."""

    app_id = "google_calendar"
    app_name = "Google Calendar"
    category = "productivity"
    default_url = "https://calendar.google.com/calendar/u/0/r"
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
            login_marker, _ = locators.find(self.page, CALENDAR_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="google_calendar_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, CALENDAR_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="google_calendar_auth_indicators")
        has_cal = auth_indicator is not None and auth_indicator.count() > 0

        authenticated = (not is_login) and has_cal and ("calendar.google.com" in current_url)

        return HealthStatus(
            ok=authenticated,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_calendar": has_cal,
                "is_login_page": is_login,
                "is_guest_mode": (not is_login) and (not has_cal),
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
            print("   Please sign in to Google Calendar in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Google Calendar session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Google Calendar verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("create_event", "create", "new"):
            title = kwargs.get("title") or kwargs.get("name") or kwargs.get("payload") or "New Event"
            return self._create_event(title)

        elif action in ("list_events", "events", "list"):
            return self._list_events()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _create_event(self, title: str) -> BotResult:
        """Creates a calendar event."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot create event: Google Calendar is not authenticated. Run 'python bot.py google_calendar login' first.",
                action="create_event",
            )

        create_btn, _ = locators.find(self.page, CALENDAR_SELECTORS["create_button"], timeout_ms=3000, element_key="google_calendar_create_button")
        if not create_btn:
            # Fallback keyboard shortcut 'c'
            self.page.keyboard.press("c")
        else:
            create_btn.click()
            time.sleep(0.5)
            event_opt = self.page.locator('div[role="menuitem"]:has-text("Event")').first
            if event_opt.count() > 0:
                event_opt.click()

        time.sleep(1.0)
        title_in, _ = locators.find(self.page, CALENDAR_SELECTORS["title_input"], timeout_ms=2500, element_key="google_calendar_title_input")
        if not title_in:
            return BotResult(success=False, error="Could not locate event title input.", action="create_event")

        title_in.click()
        HumanMovement.type_text(title_in, title)
        time.sleep(0.5)

        save_btn, _ = locators.find(self.page, CALENDAR_SELECTORS["save_button"], timeout_ms=2000, element_key="google_calendar_save_button")
        if save_btn:
            save_btn.click()
            time.sleep(1.5)

        return BotResult(
            success=True,
            text=f"✅ Created Google Calendar event: '{title}'",
            data={"title": title},
            action="create_event",
        )

    def _list_events(self) -> BotResult:
        """Reads visible events from calendar."""
        event_els = self.page.locator('div[role="button"][data-eventid], div.jptWS').all()
        events = []
        for e in event_els[:15]:
            txt = e.inner_text().strip().split("\n")[0]
            if txt and txt not in events:
                events.append(txt)

        lines = [f"Found {len(events)} Google Calendar events:"]
        for ev in events:
            lines.append(f"  📅 {ev}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"events": events},
            action="list_events",
        )
