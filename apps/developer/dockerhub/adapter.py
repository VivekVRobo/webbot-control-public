"""
Docker Hub Production Automation Adapter
Provides full-capability browser automation for https://hub.docker.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.developer.dockerhub.selectors import DOCKERHUB_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.dockerhub")


class DockerHubBot(BaseWebAppBot):
    """Production automation adapter for Docker Hub."""

    app_id = "dockerhub"
    app_name = "Docker Hub"
    category = "developer"
    default_url = "https://hub.docker.com/"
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
            login_marker, _ = locators.find(self.page, DOCKERHUB_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="dockerhub_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, DOCKERHUB_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="dockerhub_auth_indicators")
        has_user = auth_indicator is not None and auth_indicator.count() > 0

        # Docker Hub repos can be browsed publicly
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
            print("   Please sign in to Docker Hub in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Docker Hub session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Docker Hub verified at {status.active_url}")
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

        if action in ("search", "search_repositories", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_repositories(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search_repositories(self, query: str) -> BotResult:
        """Searches container repositories on Docker Hub."""
        url = f"https://hub.docker.com/search?q={quote_plus(str(query))}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.5)

        card_els = self.page.locator('div[data-testid="searchResultCard"], a[data-testid="repositoryCardTitle"]').all()
        repos = []
        for c in card_els[:15]:
            txt = c.inner_text().strip().split("\n")[0]
            if txt and txt not in repos:
                repos.append(txt)

        lines = [f"Found {len(repos)} Docker repositories for '{query}':"]
        for r in repos:
            lines.append(f"  🐳 {r}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"repositories": repos, "query": query},
            action="search_repositories",
        )
