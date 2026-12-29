"""
TradingView Production Automation Adapter
Provides full-capability browser automation for https://www.tradingview.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
from typing import ClassVar

from apps.commerce.tradingview.selectors import TRADINGVIEW_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.tradingview")


class TradingViewBot(BaseWebAppBot):
    """Production automation adapter for TradingView."""

    app_id = "tradingview"
    app_name = "TradingView"
    category = "commerce"
    default_url = "https://www.tradingview.com/markets/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, TRADINGVIEW_SELECTORS["auth_indicators"], timeout_ms=1000, element_key="tradingview_auth_indicators")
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
            print(f"🔑 {self.app_name} AUTHENTICATION (OPTIONAL)")
            print("   Log in or press Enter to continue as guest...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False
            return True
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("market_summary", "markets", "list"):
            return self._market_summary()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _market_summary(self) -> BotResult:
        """Reads major market ticker prices."""
        rows = self.page.locator('tr[data-row-key], table tbody tr, a[href*="/symbols/"]').all()
        quotes = []
        for r in rows[:25]:
            txt = " ".join(r.inner_text().strip().split())
            if txt and len(txt) > 1 and txt not in quotes:
                quotes.append(txt[:80])
                if len(quotes) >= 10:
                    break

        lines = [f"Found {len(quotes)} TradingView market quotes:"]
        for q in quotes:
            lines.append(f"  📈 {q}")

        if not quotes:
            from core.policy.challenge_detector import detect_page_challenge
            ch = detect_page_challenge(self.page)
            err = ch.reason if ch.detected else f"No TradingView quotes extracted (title: {self.page.title()!r})"
            return BotResult(success=False, text="\n".join(lines), data={"quotes": []}, error=err, action="market_summary")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"quotes": quotes},
            action="market_summary",
        )
