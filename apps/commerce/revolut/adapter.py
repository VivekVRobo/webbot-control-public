"""
Revolut Production Automation Adapter
Provides full-capability browser automation for https://app.revolut.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.commerce.revolut.selectors import REVOLUT_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.revolut")


class RevolutBot(BaseWebAppBot):
    """Production automation adapter for Revolut."""

    app_id = "revolut"
    app_name = "Revolut"
    category = "commerce"
    default_url = "https://app.revolut.com/home"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/start" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, REVOLUT_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="revolut_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, REVOLUT_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="revolut_auth_indicators")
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
            print("   Please sign in to Revolut in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Revolut session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Revolut verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("read_balance", "balance", "read"):
            return self._read_balance()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _read_balance(self) -> BotResult:
        """Reads home balance."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot read balance: Revolut is not authenticated. Run 'python bot.py revolut login' first.",
                action="read_balance",
            )

        bal_el = self.page.locator('div[data-testid="home-balance-widget"] h1, h1').first
        balance = bal_el.inner_text().strip() if bal_el.count() > 0 else "N/A"

        return BotResult(
            success=True,
            text=f"Revolut Balance: {balance}",
            data={"balance": balance},
            action="read_balance",
        )
