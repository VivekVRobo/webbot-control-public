"""
Twitch Production Automation Adapter
Provides full-capability browser automation for https://www.twitch.tv across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.media.twitch.selectors import TWITCH_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.twitch")


class TwitchBot(BaseWebAppBot):
    """Production automation adapter for Twitch."""

    app_id = "twitch"
    app_name = "Twitch"
    category = "media"
    default_url = "https://www.twitch.tv/directory"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, TWITCH_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="twitch_auth_indicators")
        has_nav = auth_indicator is not None and auth_indicator.count() > 0

        # Twitch is publicly watchable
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
            print("   Please sign in to Twitch in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Twitch session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Twitch verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("list_streams", "streams", "list"):
            return self._list_streams()

        elif action in ("search", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_streams(self) -> BotResult:
        """Lists live streams on directory."""
        stream_els = self.page.locator('a[data-a-target="preview-card-title-link"]').all()
        streams = []
        for s in stream_els[:12]:
            title = s.inner_text().strip()
            href = s.get_attribute("href") or ""
            if title:
                streams.append({"title": title, "url": f"https://www.twitch.tv{href}" if href else ""})

        lines = [f"Found {len(streams)} live Twitch streams:"]
        for st in streams:
            lines.append(f"  🎮 {st['title']}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"streams": streams},
            action="list_streams",
        )

    def _search(self, query: str) -> BotResult:
        """Searches streams or games."""
        url = f"https://www.twitch.tv/search?term={quote_plus(str(query))}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.5)
        return self._list_streams()
