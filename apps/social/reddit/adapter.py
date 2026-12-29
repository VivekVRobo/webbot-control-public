"""
Reddit Production Automation Adapter
Provides full-capability browser automation for https://www.reddit.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.social.reddit.selectors import REDDIT_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.reddit")


class RedditBot(BaseWebAppBot):
    """Production automation adapter for Reddit."""

    app_id = "reddit"
    app_name = "Reddit"
    category = "social"
    default_url = "https://www.reddit.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url or "/register" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, REDDIT_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="reddit_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, REDDIT_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="reddit_auth_indicators")
        has_account = auth_indicator is not None and auth_indicator.count() > 0

        # Note: Reddit can be browsed without login (Guest mode), but actions like voting/posting require auth
        authenticated = (not is_login) and has_account

        return HealthStatus(
            ok=True,  # reddit is accessible in guest or authed mode
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_account": has_account,
                "is_login_page": is_login,
                "is_guest_mode": (not is_login) and (not has_account),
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
            print("   Please sign in to Reddit in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Reddit session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Reddit verified at {status.active_url}")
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

        if action in ("read_feed", "feed", "posts", "read"):
            limit = int(kwargs.get("limit") or 10)
            return self._read_feed(limit)

        elif action in ("search", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _read_feed(self, limit: int = 10) -> BotResult:
        """Reads recent feed submissions (works both authed and guest mode)."""
        posts = []
        # Support shreddit-post custom elements
        shreddit_posts = self.page.locator("shreddit-post").all()
        if shreddit_posts:
            for p in shreddit_posts[:limit]:
                title = p.get_attribute("post-title") or p.inner_text().split("\n")[0]
                author = p.get_attribute("author") or "redditor"
                subreddit = p.get_attribute("subreddit-prefixed-name") or "r/all"
                posts.append({"title": title, "author": author, "subreddit": subreddit})
        else:
            # Fallback classic/redesign selectors
            titles = self.page.locator('h3, a[slot="title"]').all()
            for t in titles[:limit]:
                txt = t.inner_text().strip()
                if txt and len(txt) > 5:
                    posts.append({"title": txt, "author": "redditor", "subreddit": "r/all"})

        lines = [f"Found {len(posts)} Reddit posts:"]
        for p in posts:
            lines.append(f"  • [{p['subreddit']}] {p['title']}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"posts": posts},
            action="read_feed",
        )

    def _search(self, query: str) -> BotResult:
        """Searches Reddit."""
        search_in, _ = locators.find(self.page, REDDIT_SELECTORS["search_input"], timeout_ms=2000, element_key="reddit_search_input")
        if not search_in:
            return BotResult(success=False, error="Could not find Reddit search input.", action="search")

        search_in.click()
        HumanMovement.type_text(search_in, query)
        self.page.keyboard.press("Enter")
        time.sleep(2.5)

        return self._read_feed(limit=10)
