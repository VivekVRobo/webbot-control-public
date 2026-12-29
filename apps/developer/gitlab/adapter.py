"""
GitLab Production Automation Adapter
Provides full-capability browser automation for https://gitlab.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.developer.gitlab.selectors import GITLAB_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.gitlab")


class GitLabBot(BaseWebAppBot):
    """Production automation adapter for GitLab."""

    app_id = "gitlab"
    app_name = "GitLab"
    category = "developer"
    default_url = "https://gitlab.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.CODE_SEARCH,
        BotCapability.ISSUE_TRACKING,
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/users/sign_in" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, GITLAB_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="gitlab_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, GITLAB_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="gitlab_auth_indicators")
        has_nav = auth_indicator is not None and auth_indicator.count() > 0

        # Public exploration is possible without auth
        authenticated = (not is_login) and has_nav

        return HealthStatus(
            ok=True,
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
            print("   Please sign in to GitLab in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying GitLab session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ GitLab verified at {status.active_url}")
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

        if action in ("search", "search_projects", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_projects(query)

        elif action in ("list_issues", "issues"):
            return self._list_issues()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search_projects(self, query: str) -> BotResult:
        """Searches projects on GitLab."""
        search_url = f"https://gitlab.com/search?search={quote_plus(str(query))}&nav_source=navbar&project_id=&group_id=&search_code=false&repository_ref="
        self.page.goto(search_url, wait_until="domcontentloaded")
        time.sleep(2.0)

        proj_els = self.page.locator('div.search-result-row, li.project-row, a[data-testid="project-cell-name-link"]').all()
        results = []
        for p in proj_els[:15]:
            txt = p.inner_text().strip().split("\n")[0]
            if txt:
                results.append(txt)

        lines = [f"Found {len(results)} GitLab search results for '{query}':"]
        for r in results:
            lines.append(f"  • {r}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"results": results, "query": query},
            action="search_projects",
        )

    def _list_issues(self) -> BotResult:
        """Lists issues in current project view."""
        issue_els = self.page.locator('li.issue, a[data-testid="issuable-title-link"]').all()
        issues = []
        for i in issue_els[:15]:
            txt = i.inner_text().strip().split("\n")[0]
            if txt:
                issues.append(txt)

        lines = [f"Found {len(issues)} GitLab issues:"]
        for is_ in issues:
            lines.append(f"  • {is_}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"issues": issues},
            action="list_issues",
        )
