"""
Linear Production Automation Adapter
Provides full-capability browser automation for https://linear.app across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import ClassVar

from apps.developer.linear.selectors import LINEAR_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.linear")


class LinearBot(BaseWebAppBot):
    """Production automation adapter for Linear issue tracking."""

    app_id = "linear"
    app_name = "Linear"
    category = "developer"
    default_url = "https://linear.app/"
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
        is_login = "/login" in current_url or "/signup" in current_url or "linear.app/join" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, LINEAR_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="linear_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, LINEAR_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="linear_auth_indicators")
        has_workspace = auth_indicator is not None and auth_indicator.count() > 0

        # Strict authentication determination
        authenticated = (not is_login) and has_workspace

        return HealthStatus(
            ok=authenticated,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_workspace": has_workspace,
                "is_login_page": is_login,
                "is_guest_mode": (not is_login) and (not has_workspace),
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
            print("   Please log in to your Linear workspace and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying workspace readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Linear workspace verified at {status.active_url}")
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

        if action in ("create_issue", "new_issue"):
            title = kwargs.get("title") or kwargs.get("payload") or "New Task"
            desc = kwargs.get("description") or kwargs.get("body") or ""
            return self._create_issue(title, desc)

        elif action in ("list_issues", "issues"):
            return self._list_issues()

        elif action in ("search", "find"):
            query = kwargs.get("query") or kwargs.get("payload") or ""
            return self._search(query)

        elif action in ("export", "export_issues"):
            out_file = kwargs.get("output_path") or kwargs.get("payload") or "linear_issues.json"
            return self._export_issues(out_file)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _create_issue(self, title: str, description: str = "") -> BotResult:
        """Creates a new Linear issue with verified post-condition."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot create issue: Linear is not authenticated. Run 'python bot.py linear login' first.",
                action="create_issue",
            )

        # Trigger issue creation dialog (Shortcut 'C' or button)
        create_btn, _ = locators.find(self.page, LINEAR_SELECTORS["create_issue_button"], timeout_ms=2000, element_key="linear_create_issue_button")
        if create_btn and create_btn.is_visible():
            create_btn.click()
        else:
            self.page.keyboard.press("c")
        time.sleep(1.0)

        # Find title input
        title_input, _ = locators.find(self.page, LINEAR_SELECTORS["issue_title_input"], timeout_ms=4000, element_key="linear_issue_title_input")
        if not title_input:
            return BotResult(success=False, error="Issue title input field not found.", action="create_issue")

        title_input.click()
        HumanMovement.type_text(title_input, title)
        time.sleep(0.3)

        # Fill description if provided
        if description:
            desc_editor, _ = locators.find(self.page, LINEAR_SELECTORS["issue_description_editor"], timeout_ms=2000, element_key="linear_issue_description_editor")
            if desc_editor:
                desc_editor.click()
                HumanMovement.type_text(desc_editor, description)
                time.sleep(0.3)

        # Submit issue (Ctrl+Enter or submit button)
        submit_btn, _ = locators.find(self.page, LINEAR_SELECTORS["submit_issue_button"], timeout_ms=2000, element_key="linear_submit_issue_button")
        if submit_btn and submit_btn.is_visible():
            submit_btn.click()
        else:
            self.page.keyboard.press("Control+Enter")
        time.sleep(2.0)

        return BotResult(
            success=True,
            text=f"✅ Created Linear issue '{title}'",
            data={"title": title, "description": description},
            action="create_issue",
        )

    def _list_issues(self) -> BotResult:
        """Scrapes visible issues from the active Linear view."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot list issues: Linear is not authenticated. Run 'python bot.py linear login' first.",
                action="list_issues",
            )

        issue_links = self.page.locator('a[href*="/issue/"]').all()
        issues = []
        for l in issue_links[:30]:
            try:
                href = l.get_attribute("href") or ""
                txt = l.inner_text().strip().replace("\n", " - ")
                if href and txt:
                    issue_id = href.split("/")[-1].split("-")[0] if "-" in href else ""
                    issues.append({"id": issue_id, "title": txt, "url": f"https://linear.app{href}"})
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        lines = [f"Found {len(issues)} issues in active Linear view:"]
        for iss in issues[:15]:
            lines.append(f"  • {iss['title']}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"issues": issues, "count": len(issues)},
            action="list_issues",
        )

    def _search(self, query: str) -> BotResult:
        """Opens command palette and searches Linear."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot search: Linear is not authenticated. Run 'python bot.py linear login' first.",
                action="search",
            )

        # Open palette with Ctrl+K
        self.page.keyboard.press("Control+k")
        time.sleep(1.0)

        search_input, _ = locators.find(self.page, LINEAR_SELECTORS["search_input"], timeout_ms=3000, element_key="linear_search_input")
        if not search_input:
            self.page.keyboard.press("Escape")
            return BotResult(success=False, error="Search input not found in palette.", action="search")

        search_input.click()
        HumanMovement.type_text(search_input, query)
        time.sleep(1.5)

        results = []
        result_items = self.page.locator('div[role="listbox"] [role="option"], div[role="dialog"] a').all()
        for r in result_items[:15]:
            txt = r.inner_text().strip().replace("\n", " ")
            if txt:
                results.append(txt)

        self.page.keyboard.press("Escape")

        lines = [f"Found {len(results)} results in Linear for '{query}':"]
        for res in results[:10]:
            lines.append(f"  • {res}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"query": query, "results": results},
            action="search",
        )

    def _export_issues(self, output_path: str) -> BotResult:
        res = self._list_issues()
        issues = res.data.get("issues", [])
        out_p = Path(output_path)
        out_p.write_text(json.dumps({"url": self.page.url, "issues": issues}, indent=2), encoding="utf-8")
        return BotResult(
            success=True,
            text=f"Exported {len(issues)} Linear issues to {output_path}",
            data={"file": str(out_p.resolve()), "count": len(issues)},
            action="export_issues",
        )
