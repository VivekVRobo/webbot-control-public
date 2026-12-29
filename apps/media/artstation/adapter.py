"""
ArtStation Production Automation Adapter
Provides full-capability browser automation for https://www.artstation.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.media.artstation.selectors import ARTSTATION_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.artstation")


class ArtStationBot(BaseWebAppBot):
    """Production automation adapter for ArtStation."""

    app_id = "artstation"
    app_name = "ArtStation"
    category = "media"
    default_url = "https://www.artstation.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, ARTSTATION_SELECTORS["auth_indicators"], timeout_ms=1000, element_key="artstation_auth_indicators")
        has_user = auth_indicator is not None and auth_indicator.count() > 0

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
            print("   Please sign in to ArtStation in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying ArtStation session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ ArtStation verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("search_artwork", "search", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_artwork(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search_artwork(self, query: str) -> BotResult:
        """Searches 3D/digital artworks on ArtStation."""
        url = f"https://www.artstation.com/search?sort_by=relevance&query={quote_plus(str(query))}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.5)

        art_els = self.page.locator('a[href*="/artwork/"]').all()
        artworks = []
        for a in art_els[:10]:
            title = a.get_attribute("title") or a.inner_text().strip().split("\n")[0]
            if title and title not in artworks:
                artworks.append(title)

        lines = [f"Found {len(artworks)} ArtStation artworks for '{query}':"]
        for ar in artworks:
            lines.append(f"  🎨 {ar}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"artworks": artworks, "query": query},
            action="search_artwork",
        )
