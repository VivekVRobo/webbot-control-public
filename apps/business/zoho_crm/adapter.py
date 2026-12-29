"""
Zoho CRM Production Automation Adapter
Provides full-capability browser automation for https://crm.zoho.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.business.zoho_crm.selectors import ZOHO_CRM_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.zoho_crm")


class ZohoCRMBot(BaseWebAppBot):
    """Production automation adapter for Zoho CRM."""

    app_id = "zoho_crm"
    app_name = "Zoho CRM"
    category = "business"
    default_url = "https://crm.zoho.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "accounts.zoho.com" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, ZOHO_CRM_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="zoho_crm_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, ZOHO_CRM_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="zoho_crm_auth_indicators")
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
            print("   Please sign in to Zoho CRM in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Zoho CRM session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Zoho CRM verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("list_leads", "leads", "list"):
            return self._list_leads()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_leads(self) -> BotResult:
        """Lists CRM leads."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot list leads: Zoho CRM is not authenticated. Run 'python bot.py zoho_crm login' first.",
                action="list_leads",
            )

        lead_els = self.page.locator("table tbody tr, a[data-crm-id]").all()
        leads = []
        for l in lead_els[:15]:
            txt = l.inner_text().strip().split("\n")[0]
            if txt and txt not in leads:
                leads.append(txt)

        lines = [f"Found {len(leads)} Zoho CRM leads:"]
        for ld in leads:
            lines.append(f"  🏢 {ld}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"leads": leads},
            action="list_leads",
        )
