"""
Asana Production Automation Adapter
Provides full-capability browser automation for https://app.asana.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.productivity.asana.selectors import ASANA_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.asana")


class AsanaBot(BaseWebAppBot):
    """Production automation adapter for Asana."""

    app_id = "asana"
    app_name = "Asana"
    category = "productivity"
    default_url = "https://app.asana.com/"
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
        is_login = "/login" in current_url or "/signup" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, ASANA_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="asana_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, ASANA_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="asana_auth_indicators")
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
            print("   Please sign in to Asana in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Asana session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Asana verified at {status.active_url}")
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

        if action in ("create_task", "create", "new"):
            name = kwargs.get("name") or kwargs.get("title") or kwargs.get("payload") or ""
            return self._create_task(name)

        elif action in ("read_tasks", "tasks", "list"):
            return self._read_tasks()

        elif action in ("search", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _create_task(self, name: str) -> BotResult:
        """Creates a new Asana task via quick create."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot create task: Asana is not authenticated. Run 'python bot.py asana login' first.",
                action="create_task",
            )

        if not name:
            return BotResult(success=False, error="Task name cannot be empty.", action="create_task")

        create_btn, _ = locators.find(self.page, ASANA_SELECTORS["create_button"], timeout_ms=3000, element_key="asana_create_button")
        if not create_btn:
            # Try keyboard shortcut 'Tab+Q' in Asana
            self.page.keyboard.press("Tab+Q")
        else:
            create_btn.click()
            time.sleep(0.5)
            # Click Task in menu if dropdown appears
            task_opt = self.page.locator('div[role="menuitem"]:has-text("Task")').first
            if task_opt.count() > 0:
                task_opt.click()

        time.sleep(1.0)
        name_in, _ = locators.find(self.page, ASANA_SELECTORS["task_name_input"], timeout_ms=2000, element_key="asana_task_name_input")
        if not name_in:
            return BotResult(success=False, error="Could not locate Task name input field.", action="create_task")

        name_in.click()
        HumanMovement.type_text(name_in, name)
        self.page.keyboard.press("Enter")
        time.sleep(1.0)

        return BotResult(
            success=True,
            text=f"✅ Created Asana task: '{name}'",
            data={"name": name},
            action="create_task",
        )

    def _read_tasks(self) -> BotResult:
        """Reads visible tasks in current project or list."""
        task_els = self.page.locator('div.ItemRow, div.TaskList-row').all()
        tasks = []
        for t in task_els[:20]:
            txt = t.inner_text().strip().split("\n")[0]
            if txt and len(txt) > 2:
                tasks.append(txt)

        lines = [f"Found {len(tasks)} tasks in Asana:"]
        for tk in tasks:
            lines.append(f"  • {tk}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"tasks": tasks},
            action="read_tasks",
        )

    def _search(self, query: str) -> BotResult:
        """Searches Asana."""
        search_in, _ = locators.find(self.page, ASANA_SELECTORS["search_input"], timeout_ms=2000, element_key="asana_search_input")
        if not search_in:
            return BotResult(success=False, error="Could not locate search bar.", action="search")

        search_in.click()
        HumanMovement.type_text(search_in, query)
        self.page.keyboard.press("Enter")
        time.sleep(2.0)

        return self._read_tasks()
