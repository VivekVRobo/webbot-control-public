"""
Vimeo Production Automation Adapter
Provides full-capability browser automation for https://vimeo.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.media.vimeo.selectors import VIMEO_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.vimeo")


class VimeoBot(BaseWebAppBot):
    """Production automation adapter for Vimeo."""

    app_id = "vimeo"
    app_name = "Vimeo"
    category = "media"
    default_url = "https://vimeo.com/watch"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, VIMEO_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="vimeo_auth_indicators")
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
            print("   Please sign in to Vimeo in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Vimeo session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Vimeo verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("list_videos", "videos", "list"):
            return self._list_videos()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_videos(self) -> BotResult:
        """Lists featured videos on Vimeo."""
        video_els = self.page.locator('div[data-testid="video-card"], a[href^="/"]').all()
        videos = []
        for v in video_els[:15]:
            txt = v.inner_text().strip().split("\n")[0]
            if txt and len(txt) > 5 and txt not in videos:
                videos.append(txt)

        lines = [f"Found {len(videos)} Vimeo videos:"]
        for vd in videos:
            lines.append(f"  🎬 {vd}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"videos": videos},
            action="list_videos",
        )
