"""
Cloudflare Dashboard Production Automation Adapter
Provides full-capability browser automation for https://dash.cloudflare.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.developer.cloudflare.selectors import CLOUDFLARE_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.cloudflare")


class CloudflareBot(BaseWebAppBot):
    """Production automation adapter for Cloudflare Dashboard."""

    app_id = "cloudflare"
    app_name = "Cloudflare Dashboard"
    category = "developer"
    default_url = "https://dash.cloudflare.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url or "/sign-up" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, CLOUDFLARE_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="cloudflare_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, CLOUDFLARE_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="cloudflare_auth_indicators")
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
            print("   Please sign in to Cloudflare in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Cloudflare session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Cloudflare verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("list_zones", "zones", "list"):
            return self._list_zones()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_zones(self) -> BotResult:
        """Lists registered domains / zones."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot list zones: Cloudflare is not authenticated. Run 'python bot.py cloudflare login' first.",
                action="list_zones",
            )

        zone_els = self.page.locator('a[data-testid="zone-name"], tr[data-testid="zone-row"]').all()
        zones = []
        for z in zone_els[:15]:
            txt = z.inner_text().strip().split("\n")[0]
            if txt and txt not in zones:
                zones.append(txt)

        lines = [f"Found {len(zones)} Cloudflare zones:"]
        for zn in zones:
            lines.append(f"  🌐 {zn}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"zones": zones},
            action="list_zones",
        )
