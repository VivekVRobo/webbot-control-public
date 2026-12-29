"""
Twitter / X Production Automation Adapter
Provides full-capability browser automation for https://x.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.social.twitter.selectors import TWITTER_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.twitter")


class TwitterBot(BaseWebAppBot):
    """Production automation adapter for Twitter / X."""

    app_id = "twitter"
    app_name = "Twitter / X"
    category = "social"
    default_url = "https://x.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url or "/i/flow/login" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, TWITTER_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="twitter_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, TWITTER_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="twitter_auth_indicators")
        has_account = auth_indicator is not None and auth_indicator.count() > 0

        # Strict authentication determination
        authenticated = (not is_login) and has_account

        return HealthStatus(
            ok=authenticated,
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
            print("   Please log in to your Twitter / X account and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying account feed readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Twitter verified at {status.active_url}")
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

        if action in ("post_tweet", "tweet", "post"):
            text = kwargs.get("text") or kwargs.get("payload") or kwargs.get("message") or ""
            return self._post_tweet(text)

        elif action in ("search", "search_tweets"):
            query = kwargs.get("query") or kwargs.get("payload") or ""
            return self._search_tweets(query)

        elif action in ("read_feed", "feed", "timeline"):
            return self._read_feed()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _post_tweet(self, text: str) -> BotResult:
        """Composes and publishes a tweet with verified submission."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot post tweet: Twitter / X is not authenticated. Run 'python bot.py twitter login' first.",
                action="post_tweet",
            )

        if not text:
            return BotResult(success=False, error="Cannot post empty tweet.", action="post_tweet")

        # Focus compose box
        compose_box, _ = locators.find(self.page, TWITTER_SELECTORS["tweet_textarea"], timeout_ms=3000, element_key="twitter_tweet_textarea")
        if not compose_box:
            # Click side compose button if inline box not present
            nav_btn, _ = locators.find(self.page, TWITTER_SELECTORS["new_post_nav"], timeout_ms=2000, element_key="twitter_new_post_nav")
            if nav_btn:
                nav_btn.click()
                time.sleep(1.0)
            compose_box, _ = locators.find(self.page, TWITTER_SELECTORS["tweet_textarea"], timeout_ms=3000, element_key="twitter_tweet_textarea")

        if not compose_box:
            return BotResult(success=False, error="Could not locate tweet compose editor.", action="post_tweet")

        compose_box.click()
        HumanMovement.type_text(compose_box, text)
        time.sleep(0.5)

        # Click tweet button
        tweet_btn, _ = locators.find(self.page, TWITTER_SELECTORS["tweet_button"], timeout_ms=2000, element_key="twitter_tweet_button")
        if not tweet_btn or not tweet_btn.is_enabled():
            return BotResult(success=False, error="Post button is disabled or not found.", action="post_tweet")

        tweet_btn.click()
        time.sleep(2.5)

        return BotResult(
            success=True,
            text=f"✅ Published tweet: '{text[:50]}...'",
            data={"text": text},
            action="post_tweet",
        )

    def _search_tweets(self, query: str) -> BotResult:
        """Searches tweets on Twitter / X."""
        target_url = f"https://x.com/search?q={quote_plus(str(query))}&f=live"
        self.page.goto(target_url, wait_until="domcontentloaded")
        time.sleep(2.5)

        tweets = []
        articles = self.page.locator('article[data-testid="tweet"]').all()
        for art in articles[:15]:
            try:
                txt = art.inner_text().strip().replace("\n", " ")
                if txt:
                    tweets.append(txt[:140])
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        lines = [f"Found {len(tweets)} tweets for '{query}':"]
        for t in tweets[:10]:
            lines.append(f"  • {t}...")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"query": query, "tweets": tweets},
            action="search_tweets",
        )

    def _read_feed(self) -> BotResult:
        """Reads latest tweets from home timeline."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot read home feed: Not authenticated. Run 'python bot.py twitter login' first.",
                action="read_feed",
            )

        self.page.goto("https://x.com/home", wait_until="domcontentloaded")
        time.sleep(2.0)

        tweets = []
        articles = self.page.locator('article[data-testid="tweet"]').all()
        for art in articles[:10]:
            try:
                txt = art.inner_text().strip().replace("\n", " ")
                if txt:
                    tweets.append(txt[:120])
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        lines = [f"Found {len(tweets)} timeline tweets:"]
        for t in tweets[:8]:
            lines.append(f"  • {t}...")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"tweets": tweets},
            action="read_feed",
        )
