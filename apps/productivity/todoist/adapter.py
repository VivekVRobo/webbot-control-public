"""
Todoist Production Automation Adapter
Provides full-capability browser automation for https://app.todoist.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.productivity.todoist.selectors import TODOIST_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.todoist")


class TodoistBot(BaseWebAppBot):
    """Production automation adapter for Todoist."""

    app_id = "todoist"
    app_name = "Todoist"
    category = "productivity"
    default_url = "https://app.todoist.com/app/today"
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
        is_login = "/auth/login" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, TODOIST_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="todoist_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, TODOIST_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="todoist_auth_indicators")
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
            print("   Please sign in to Todoist in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Todoist session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Todoist verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("create_task", "create", "add_task"):
            text = kwargs.get("text") or kwargs.get("name") or kwargs.get("title") or kwargs.get("payload") or ""
            return self._create_task(text)

        elif action in ("read_tasks", "tasks", "list"):
            return self._read_tasks()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _create_task(self, text: str) -> BotResult:
        """Adds a new task in Todoist."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot create task: Todoist is not authenticated. Run 'python bot.py todoist login' first.",
                action="create_task",
            )

        if not text:
            return BotResult(success=False, error="Task content cannot be empty.", action="create_task")

        # Press keyboard shortcut 'q' for quick add
        self.page.keyboard.press("q")
        time.sleep(1.0)

        task_in, _ = locators.find(self.page, TODOIST_SELECTORS["task_content_input"], timeout_ms=2500, element_key="todoist_task_content_input")
        if not task_in:
            return BotResult(success=False, error="Could not locate Todoist task content input.", action="create_task")

        task_in.click()
        HumanMovement.type_text(task_in, text)
        time.sleep(0.3)
        self.page.keyboard.press("Enter")
        time.sleep(1.0)

        return BotResult(
            success=True,
            text=f"✅ Created Todoist task: '{text}'",
            data={"text": text},
            action="create_task",
        )

    def _read_tasks(self) -> BotResult:
        """Reads visible tasks for today."""
        task_els = self.page.locator('li[data-testid="task-list-item"], div.task_content').all()
        tasks = []
        for t in task_els[:15]:
            txt = t.inner_text().strip().split("\n")[0]
            if txt and len(txt) > 2 and txt not in tasks:
                tasks.append(txt)

        lines = [f"Found {len(tasks)} Todoist tasks:"]
        for tk in tasks:
            lines.append(f"  ✓ {tk}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"tasks": tasks},
            action="read_tasks",
        )
