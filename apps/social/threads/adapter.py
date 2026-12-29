"""
Threads Production Automation Adapter
Provides full-capability browser automation for https://www.threads.net across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.social.threads.selectors import THREADS_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.threads")


class ThreadsBot(BaseWebAppBot):
    """Production automation adapter for Threads."""

    app_id = "threads"
    app_name = "Threads"
    category = "social"
    default_url = "https://www.threads.net/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, THREADS_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="threads_auth_indicators")
        has_nav = auth_indicator is not None and auth_indicator.count() > 0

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
            print("   Please sign in to Threads in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Threads session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Threads verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("read_feed", "feed", "posts", "list"):
            return self._read_feed()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _read_feed(self) -> BotResult:
        """Reads recent feed threads."""
        text_els = self.page.locator('span[dir="auto"]').all()
        threads = []
        for t in text_els[:15]:
            txt = t.inner_text().strip()
            if txt and len(txt) > 10 and txt not in threads:
                threads.append(txt)

        lines = [f"Found {len(threads)} Threads posts:"]
        for th in threads:
            lines.append(f"  🧵 {th}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"threads": threads},
            action="read_feed",
        )
