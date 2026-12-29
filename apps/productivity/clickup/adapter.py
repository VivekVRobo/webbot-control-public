"""
ClickUp Production Automation Adapter
Provides full-capability browser automation for https://app.clickup.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.productivity.clickup.selectors import CLICKUP_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.clickup")


class ClickUpBot(BaseWebAppBot):
    """Production automation adapter for ClickUp."""

    app_id = "clickup"
    app_name = "ClickUp"
    category = "productivity"
    default_url = "https://app.clickup.com/"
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
        is_login = "/login" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, CLICKUP_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="clickup_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, CLICKUP_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="clickup_auth_indicators")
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
            print("   Please sign in to ClickUp in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying ClickUp session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ ClickUp verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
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

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _create_task(self, name: str) -> BotResult:
        """Creates a ClickUp task."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot create task: ClickUp is not authenticated. Run 'python bot.py clickup login' first.",
                action="create_task",
            )

        if not name:
            return BotResult(success=False, error="Task name cannot be empty.", action="create_task")

        # Press keyboard shortcut 't' to open task creator
        self.page.keyboard.press("t")
        time.sleep(1.0)

        title_in, _ = locators.find(self.page, CLICKUP_SELECTORS["task_title"], timeout_ms=2500, element_key="clickup_task_title")
        if not title_in:
            return BotResult(success=False, error="Could not locate ClickUp task title input.", action="create_task")

        title_in.click()
        HumanMovement.type_text(title_in, name)
        time.sleep(0.3)
        self.page.keyboard.press("Control+Enter")
        time.sleep(1.0)

        return BotResult(
            success=True,
            text=f"✅ Created ClickUp task: '{name}'",
            data={"name": name},
            action="create_task",
        )

    def _read_tasks(self) -> BotResult:
        """Reads visible tasks."""
        task_els = self.page.locator('div[data-test="task-row"], div.cu-task-row').all()
        tasks = []
        for t in task_els[:15]:
            txt = t.inner_text().strip().split("\n")[0]
            if txt and len(txt) > 2:
                tasks.append(txt)

        lines = [f"Found {len(tasks)} ClickUp tasks:"]
        for tk in tasks:
            lines.append(f"  • {tk}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"tasks": tasks},
            action="read_tasks",
        )
