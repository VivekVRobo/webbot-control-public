"""
SoundCloud Production Automation Adapter
Provides full-capability browser automation for https://soundcloud.com/discover across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.media.soundcloud.selectors import SOUNDCLOUD_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.soundcloud")


class SoundcloudBot(BaseWebAppBot):
    """Production automation adapter for SoundCloud."""

    app_id = "soundcloud"
    app_name = "SoundCloud"
    category = "media"
    default_url = "https://soundcloud.com/discover"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, SOUNDCLOUD_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="soundcloud_auth_indicators")
        has_nav = auth_indicator is not None and auth_indicator.count() > 0

        # SoundCloud allows free listening without login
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
            print("   Please sign in to SoundCloud in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying SoundCloud session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ SoundCloud verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("search", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search(self, query: str) -> BotResult:
        """Searches tracks on SoundCloud."""
        url = f"https://soundcloud.com/search?q={quote_plus(str(query))}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.5)

        track_els = self.page.locator('a.soundTitle__title, a[href*="/"]:has(span)').all()
        tracks = []
        for t in track_els[:12]:
            txt = t.inner_text().strip().split("\n")[0]
            if txt and len(txt) > 3 and txt not in tracks:
                tracks.append(txt)

        lines = [f"Found {len(tracks)} SoundCloud tracks for '{query}':"]
        for tr in tracks:
            lines.append(f"  🎵 {tr}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"tracks": tracks, "query": query},
            action="search",
        )
