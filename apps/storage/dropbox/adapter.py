"""
Dropbox Production Automation Adapter
Provides full-capability browser automation for https://www.dropbox.com/home across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.storage.dropbox.selectors import DROPBOX_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.dropbox")


class DropboxBot(BaseWebAppBot):
    """Production automation adapter for Dropbox."""

    app_id = "dropbox"
    app_name = "Dropbox"
    category = "storage"
    default_url = "https://www.dropbox.com/home"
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
            login_marker, _ = locators.find(self.page, DROPBOX_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="dropbox_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, DROPBOX_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="dropbox_auth_indicators")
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
            print("   Please sign in to Dropbox in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Dropbox session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Dropbox verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("list_files", "files", "list"):
            return self._list_files()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_files(self) -> BotResult:
        """Lists files on Dropbox."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot list files: Dropbox is not authenticated. Run 'python bot.py dropbox login' first.",
                action="list_files",
            )

        file_els = self.page.locator('tr[data-testid="file-row"], a[data-testid="file-name"], div.browse-table-row').all()
        files = []
        for f in file_els[:15]:
            txt = f.inner_text().strip().split("\n")[0]
            if txt and txt not in files:
                files.append(txt)

        lines = [f"Found {len(files)} Dropbox files:"]
        for fl in files:
            lines.append(f"  📦 {fl}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"files": files},
            action="list_files",
        )
