"""
Replicate Production Automation Adapter
Provides full-capability browser automation for https://replicate.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.ai.replicate.selectors import REPLICATE_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.replicate")


class ReplicateBot(BaseWebAppBot):
    """Production automation adapter for Replicate."""

    app_id = "replicate"
    app_name = "Replicate"
    category = "ai"
    default_url = "https://replicate.com/explore"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, REPLICATE_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="replicate_auth_indicators")
        has_nav = auth_indicator is not None and auth_indicator.count() > 0

        # Replicate models can be browsed publicly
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
            print("   Please sign in to Replicate in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Replicate session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Replicate verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("search_models", "search", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_models(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search_models(self, query: str) -> BotResult:
        """Searches AI models on Replicate."""
        url = f"https://replicate.com/explore?query={quote_plus(str(query))}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.5)

        model_els = self.page.locator('a[href^="/"][href*="/"]:has(h4), a[href*="/models/"]').all()
        models = []
        for m in model_els[:12]:
            txt = m.inner_text().strip().split("\n")[0]
            if txt and "/" in txt and txt not in models:
                models.append(txt)

        lines = [f"Found {len(models)} Replicate models for '{query}':"]
        for md in models:
            lines.append(f"  🤖 {md}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"models": models, "query": query},
            action="search_models",
        )
