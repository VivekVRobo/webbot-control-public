"""
Salesforce Production Automation Adapter
Provides full-capability browser automation for Salesforce across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.business.salesforce.selectors import SALESFORCE_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.salesforce")


class SalesforceBot(BaseWebAppBot):
    """Production automation adapter for Salesforce."""

    app_id = "salesforce"
    app_name = "Salesforce"
    category = "business"
    default_url = "https://login.salesforce.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "login.salesforce.com" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, SALESFORCE_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="salesforce_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, SALESFORCE_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="salesforce_auth_indicators")
        has_nav = auth_indicator is not None and auth_indicator.count() > 0

        authenticated = (not is_login) and has_nav and ("lightning.force.com" in current_url or "my.salesforce.com" in current_url)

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
            print("   Please sign in to Salesforce in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Salesforce session readiness...")
            for _ in range(20):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Salesforce verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("list_records", "records", "list"):
            return self._list_records()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_records(self) -> BotResult:
        """Lists records on active Salesforce view."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot list records: Salesforce is not authenticated. Run 'python bot.py salesforce login' first.",
                action="list_records",
            )

        row_els = self.page.locator('table tbody tr, a[data-refid="recordId"]').all()
        records = []
        for r in row_els[:15]:
            txt = r.inner_text().strip().split("\n")[0]
            if txt and txt not in records:
                records.append(txt)

        lines = [f"Found {len(records)} Salesforce records:"]
        for rc in records:
            lines.append(f"  🏢 {rc}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"records": records},
            action="list_records",
        )
