"""
Jira Production Automation Adapter
Provides full-capability browser automation for Jira Software / Jira Service Management across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.developer.jira.selectors import JIRA_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.jira")


class JiraBot(BaseWebAppBot):
    """Production automation adapter for Jira."""

    app_id = "jira"
    app_name = "Jira"
    category = "developer"
    default_url = "https://jira.atlassian.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.ISSUE_TRACKING,
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "id.atlassian.com/login" in current_url or "/login" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, JIRA_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="jira_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, JIRA_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="jira_auth_indicators")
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
            print("   Please sign in to Jira in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Jira session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Jira verified at {status.active_url}")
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

        if action in ("create_issue", "create", "new"):
            summary = kwargs.get("summary") or kwargs.get("title") or kwargs.get("payload") or ""
            description = kwargs.get("description") or kwargs.get("desc") or ""
            return self._create_issue(summary, description)

        elif action in ("list_issues", "issues", "list"):
            return self._list_issues()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _create_issue(self, summary: str, description: str = "") -> BotResult:
        """Creates a new Jira issue via global create button."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot create issue: Jira is not authenticated. Run 'python bot.py jira login' first.",
                action="create_issue",
            )

        if not summary:
            return BotResult(success=False, error="Issue summary cannot be empty.", action="create_issue")

        create_btn, _ = locators.find(self.page, JIRA_SELECTORS["create_button"], timeout_ms=3000, element_key="jira_create_button")
        if not create_btn:
            # Fallback Jira keyboard shortcut 'c'
            self.page.keyboard.press("c")
        else:
            create_btn.click()

        time.sleep(1.5)
        sum_in, _ = locators.find(self.page, JIRA_SELECTORS["summary_input"], timeout_ms=3000, element_key="jira_summary_input")
        if not sum_in:
            return BotResult(success=False, error="Could not locate issue summary input.", action="create_issue")

        sum_in.click()
        HumanMovement.type_text(sum_in, summary)
        time.sleep(0.5)

        submit_btn, _ = locators.find(self.page, JIRA_SELECTORS["create_submit"], timeout_ms=2000, element_key="jira_create_submit")
        if submit_btn:
            submit_btn.click()
            time.sleep(2.0)

        return BotResult(
            success=True,
            text=f"✅ Created Jira issue: '{summary}'",
            data={"summary": summary, "description": description},
            action="create_issue",
        )

    def _list_issues(self) -> BotResult:
        """Reads visible issues on active Jira board."""
        issue_els = self.page.locator('div[data-testid="platform-board-kit.ui.card-container"], a[data-testid="issue.views.issue-details.issue-layout.issue-layout"]').all()
        issues = []
        for i in issue_els[:20]:
            txt = i.inner_text().strip().split("\n")[0]
            if txt:
                issues.append(txt)

        lines = [f"Found {len(issues)} Jira issues:"]
        for is_ in issues:
            lines.append(f"  • {is_}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"issues": issues},
            action="list_issues",
        )
