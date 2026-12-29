"""
DigitalOcean Production Automation Adapter
Provides full-capability browser automation for https://cloud.digitalocean.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.developer.digitalocean.selectors import DIGITALOCEAN_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.digitalocean")


class DigitalOceanBot(BaseWebAppBot):
    """Production automation adapter for DigitalOcean."""

    app_id = "digitalocean"
    app_name = "DigitalOcean"
    category = "developer"
    default_url = "https://cloud.digitalocean.com/droplets"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, DIGITALOCEAN_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="digitalocean_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, DIGITALOCEAN_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="digitalocean_auth_indicators")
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
            print("   Please sign in to DigitalOcean in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying DigitalOcean session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ DigitalOcean verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("list_droplets", "droplets", "list"):
            return self._list_droplets()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_droplets(self) -> BotResult:
        """Lists active Droplets."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot list droplets: DigitalOcean is not authenticated. Run 'python bot.py digitalocean login' first.",
                action="list_droplets",
            )

        drop_els = self.page.locator('tr[data-testid="droplet-row"], a[href*="/droplets/"]').all()
        droplets = []
        for d in drop_els[:15]:
            txt = d.inner_text().strip().split("\n")[0]
            if txt and txt not in droplets:
                droplets.append(txt)

        lines = [f"Found {len(droplets)} DigitalOcean droplets:"]
        for dr in droplets:
            lines.append(f"  🌊 {dr}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"droplets": droplets},
            action="list_droplets",
        )
