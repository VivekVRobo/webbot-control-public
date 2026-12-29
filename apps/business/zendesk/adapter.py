"""
Zendesk Production Automation Adapter
Provides full-capability browser automation for Zendesk Support across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.business.zendesk.selectors import ZENDESK_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.zendesk")


class ZendeskBot(BaseWebAppBot):
    """Production automation adapter for Zendesk."""

    app_id = "zendesk"
    app_name = "Zendesk"
    category = "business"
    default_url = "https://www.zendesk.com/login/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.ISSUE_TRACKING,
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url or "/access/login" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, ZENDESK_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="zendesk_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, ZENDESK_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="zendesk_auth_indicators")
        has_nav = auth_indicator is not None and auth_indicator.count() > 0

        authenticated = (not is_login) and has_nav and ("zendesk.com/agent" in current_url)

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
            print("   Please sign in to Zendesk in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Zendesk session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Zendesk verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("list_tickets", "tickets", "list"):
            return self._list_tickets()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_tickets(self) -> BotResult:
        """Lists support tickets."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot list tickets: Zendesk is not authenticated. Run 'python bot.py zendesk login' first.",
                action="list_tickets",
            )

        ticket_els = self.page.locator('tr[data-test-id="view-ticket-row"], a[data-test-id="view-ticket-subject"]').all()
        tickets = []
        for t in ticket_els[:15]:
            txt = t.inner_text().strip().split("\n")[0]
            if txt and txt not in tickets:
                tickets.append(txt)

        lines = [f"Found {len(tickets)} Zendesk tickets:"]
        for tk in tickets:
            lines.append(f"  🎫 {tk}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"tickets": tickets},
            action="list_tickets",
        )
