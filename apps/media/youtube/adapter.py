"""
YouTube Studio Production Automation Adapter
Provides full-capability browser automation for https://studio.youtube.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.media.youtube.selectors import YOUTUBE_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.youtube")


class YouTubeBot(BaseWebAppBot):
    """Production automation adapter for YouTube Studio."""

    app_id = "youtube"
    app_name = "YouTube Studio"
    category = "media"
    default_url = "https://studio.youtube.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "accounts.google.com" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, YOUTUBE_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="youtube_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, YOUTUBE_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="youtube_auth_indicators")
        has_channel = auth_indicator is not None and auth_indicator.count() > 0

        authenticated = (not is_login) and has_channel and ("studio.youtube.com" in current_url)

        return HealthStatus(
            ok=authenticated,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_channel": has_channel,
                "is_login_page": is_login,
                "is_guest_mode": (not is_login) and (not has_channel),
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
            print("   Please sign in to YouTube Studio in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying YouTube Studio session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ YouTube Studio verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            if not final_status.authenticated:
                print(f"⚠️ Verification failed: url='{final_status.active_url}'")
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("list_videos", "videos", "list"):
            return self._list_videos()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _list_videos(self) -> BotResult:
        """Lists videos in YouTube Studio channel."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot list videos: YouTube Studio is not authenticated. Run 'python bot.py youtube login' first.",
                action="list_videos",
            )

        video_els = self.page.locator('a#video-title, div#video-title-container').all()
        videos = []
        for v in video_els[:15]:
            title = v.inner_text().strip().split("\n")[0]
            if title and title not in videos:
                videos.append(title)

        lines = [f"Found {len(videos)} YouTube Studio videos:"]
        for vd in videos:
            lines.append(f"  🎬 {vd}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"videos": videos},
            action="list_videos",
        )
