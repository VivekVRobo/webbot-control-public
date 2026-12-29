"""
LeetCode Production Automation Adapter
Provides full-capability browser automation for https://leetcode.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.developer.leetcode.selectors import LEETCODE_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.leetcode")


class LeetCodeBot(BaseWebAppBot):
    """Production automation adapter for LeetCode."""

    app_id = "leetcode"
    app_name = "LeetCode"
    category = "developer"
    default_url = "https://leetcode.com/problemset/"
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
        auth_indicator, _ = locators.find(self.page, LEETCODE_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="leetcode_auth_indicators")
        has_nav = auth_indicator is not None and auth_indicator.count() > 0

        # LeetCode problems can be browsed publicly
        return HealthStatus(
            ok=True,
            browser_alive=True,
            authenticated=has_nav,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_nav": has_nav,
                "is_guest_mode": not has_nav,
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
            print("   Please sign in to LeetCode in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying LeetCode session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ LeetCode verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("list_problems", "problems", "list"):
            return self._list_problems()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_problems(self) -> BotResult:
        """Lists coding problems."""
        prob_els = self.page.locator('a[href*="/problems/"]').all()
        problems = []
        for p in prob_els[:15]:
            txt = p.inner_text().strip().split("\n")[0]
            if txt and len(txt) > 3 and txt not in problems:
                problems.append(txt)

        lines = [f"Found {len(problems)} LeetCode problems:"]
        for pb in problems:
            lines.append(f"  💡 {pb}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"problems": problems},
            action="list_problems",
        )
