"""
HackerRank Production Automation Adapter
Provides full-capability browser automation for https://www.hackerrank.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.developer.hackerrank.selectors import HACKERRANK_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.hackerrank")


class HackerRankBot(BaseWebAppBot):
    """Production automation adapter for HackerRank."""

    app_id = "hackerrank"
    app_name = "HackerRank"
    category = "developer"
    default_url = "https://www.hackerrank.com/domains"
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
        auth_indicator, _ = locators.find(self.page, HACKERRANK_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="hackerrank_auth_indicators")
        has_nav = auth_indicator is not None and auth_indicator.count() > 0

        # HackerRank domains are publicly browsable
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
            print("   Please sign in to HackerRank in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying HackerRank session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ HackerRank verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("list_domains", "domains", "list"):
            return self._list_domains()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_domains(self) -> BotResult:
        """Lists coding domains/tracks."""
        domain_els = self.page.locator('a[href*="/domains/"]').all()
        domains = []
        for d in domain_els[:15]:
            txt = d.inner_text().strip().split("\n")[0]
            if txt and len(txt) > 2 and txt not in domains:
                domains.append(txt)

        lines = [f"Found {len(domains)} HackerRank domains:"]
        for dm in domains:
            lines.append(f"  🏆 {dm}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"domains": domains},
            action="list_domains",
        )
