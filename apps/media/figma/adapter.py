"""
Figma Web Production Automation Adapter
Provides full-capability browser automation for https://www.figma.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.media.figma.selectors import FIGMA_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.figma")


class FigmaBot(BaseWebAppBot):
    """Production automation adapter for Figma Web."""

    app_id = "figma"
    app_name = "Figma"
    category = "media"
    default_url = "https://www.figma.com/files"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url or "/signup" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, FIGMA_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="figma_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, FIGMA_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="figma_auth_indicators")
        has_files = auth_indicator is not None and auth_indicator.count() > 0

        authenticated = (not is_login) and has_files

        return HealthStatus(
            ok=authenticated,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_files": has_files,
                "is_login_page": is_login,
                "is_guest_mode": (not is_login) and (not has_files),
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
            print("   Please sign in to Figma in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Figma session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Figma verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            if not final_status.authenticated:
                print(f"⚠️ Verification failed: url='{final_status.active_url}'")
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("list_files", "files", "list"):
            return self._list_files()

        elif action in ("search", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_files(self) -> BotResult:
        """Lists recent Figma files."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot list files: Figma is not authenticated. Run 'python bot.py figma login' first.",
                action="list_files",
            )

        file_els = self.page.locator('a[href*="/file/"], a[href*="/design/"]').all()
        files = []
        for f in file_els[:15]:
            title = f.inner_text().strip().split("\n")[0]
            href = f.get_attribute("href") or ""
            if title and title not in [x["name"] for x in files]:
                files.append({"name": title, "url": f"https://www.figma.com{href}" if href.startswith("/") else href})

        lines = [f"Found {len(files)} recent Figma files:"]
        for fi in files:
            lines.append(f"  🎨 {fi['name']}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"files": files},
            action="list_files",
        )

    def _search(self, query: str) -> BotResult:
        """Searches Figma files."""
        search_in, _ = locators.find(self.page, FIGMA_SELECTORS["search_input"], timeout_ms=2000, element_key="figma_search_input")
        if not search_in:
            return BotResult(success=False, error="Could not locate search bar.", action="search")

        search_in.click()
        HumanMovement.type_text(search_in, query)
        self.page.keyboard.press("Enter")
        time.sleep(2.0)

        return self._list_files()
