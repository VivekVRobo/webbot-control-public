"""
npm Production Automation Adapter
Provides full-capability browser automation for https://www.npmjs.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.developer.npm.selectors import NPM_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.npm")


class NpmBot(BaseWebAppBot):
    """Production automation adapter for npm."""

    app_id = "npm"
    app_name = "npm Registry"
    category = "developer"
    default_url = "https://www.npmjs.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.CODE_SEARCH,
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, NPM_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="npm_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, NPM_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="npm_auth_indicators")
        has_user = auth_indicator is not None and auth_indicator.count() > 0

        # npm is publicly searchable
        authenticated = (not is_login) and has_user

        return HealthStatus(
            ok=True,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_user": has_user,
                "is_login_page": is_login,
                "is_guest_mode": (not is_login) and (not has_user),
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
            print("   Please sign in to npm in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying npm session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ npm verified at {status.active_url}")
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

        if action in ("search_packages", "search", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_packages(query)

        elif action in ("view_package", "package", "view"):
            name = kwargs.get("name") or kwargs.get("package") or kwargs.get("payload") or ""
            return self._view_package(name)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search_packages(self, query: str) -> BotResult:
        """Searches npm packages."""
        url = f"https://www.npmjs.com/search?q={quote_plus(str(query))}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.0)

        pkg_els = self.page.locator('section h3, a[target="_self"] h3').all()
        packages = []
        for p in pkg_els[:15]:
            txt = p.inner_text().strip()
            if txt and txt not in packages:
                packages.append(txt)

        lines = [f"Found {len(packages)} npm packages for '{query}':"]
        for pk in packages:
            lines.append(f"  📦 {pk}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"packages": packages, "query": query},
            action="search_packages",
        )

    def _view_package(self, name: str) -> BotResult:
        """Views package page on npm."""
        url = f"https://www.npmjs.com/package/{name}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.0)

        return BotResult(
            success=True,
            text=f"Loaded npm package '{name}' at {url}",
            data={"package": name, "url": url},
            action="view_package",
        )
