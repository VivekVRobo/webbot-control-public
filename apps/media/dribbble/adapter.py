"""
Dribbble Production Automation Adapter
Provides full-capability browser automation for https://dribbble.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote

from apps.media.dribbble.selectors import DRIBBBLE_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.dribbble")


class DribbbleBot(BaseWebAppBot):
    """Production automation adapter for Dribbble."""

    app_id = "dribbble"
    app_name = "Dribbble"
    category = "media"
    default_url = "https://dribbble.com/shots"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, DRIBBBLE_SELECTORS["auth_indicators"], timeout_ms=1000, element_key="dribbble_auth_indicators")
        has_user = auth_indicator is not None and auth_indicator.count() > 0

        # Dribbble shots are publicly viewable
        return HealthStatus(
            ok=True,
            browser_alive=True,
            authenticated=has_user,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_user": has_user,
                "is_guest_mode": not has_user,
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
            print("   Please sign in to Dribbble in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Dribbble session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Dribbble verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("search_shots", "search", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_shots(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search_shots(self, query: str) -> BotResult:
        """Searches design shots on Dribbble."""
        url = f"https://dribbble.com/search/{quote(str(query), safe='')}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.5)

        shot_els = self.page.locator('li.shot-thumbnail, div[data-testid="shot-card"], li[id^="screenshot-"], a[href^="/shots/"]').all()
        shots = []
        for s in shot_els[:25]:
            txt = " ".join(s.inner_text().strip().split())
            if txt and len(txt) > 2 and txt not in shots:
                shots.append(txt[:80])
                if len(shots) >= 10:
                    break

        lines = [f"Found {len(shots)} Dribbble shots for '{query}':"]
        for sh in shots:
            lines.append(f"  🎨 {sh}")

        if not shots:
            from core.policy.challenge_detector import detect_page_challenge
            ch = detect_page_challenge(self.page)
            err = ch.reason if ch.detected else f"No Dribbble shots extracted (title: {self.page.title()!r})"
            return BotResult(success=False, text="\n".join(lines), data={"shots": [], "query": query}, error=err, action="search_shots")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"shots": shots, "query": query},
            action="search_shots",
        )
