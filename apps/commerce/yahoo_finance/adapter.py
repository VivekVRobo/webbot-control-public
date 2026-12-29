"""
Yahoo Finance Production Automation Adapter
Provides full-capability browser automation for https://finance.yahoo.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.commerce.yahoo_finance.selectors import YAHOO_FINANCE_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.yahoo_finance")


class YahooFinanceBot(BaseWebAppBot):
    """Production automation adapter for Yahoo Finance."""

    app_id = "yahoo_finance"
    app_name = "Yahoo Finance"
    category = "commerce"
    default_url = "https://finance.yahoo.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, YAHOO_FINANCE_SELECTORS["auth_indicators"], timeout_ms=1000, element_key="yahoo_finance_auth_indicators")
        has_user = auth_indicator is not None and auth_indicator.count() > 0

        # Yahoo Finance quotes are completely public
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

        if action in ("get_quote", "quote", "search"):
            symbol = kwargs.get("symbol") or kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or "AAPL"
            return self._get_quote(symbol)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _get_quote(self, symbol: str) -> BotResult:
        """Fetches stock quote for symbol."""
        from urllib.parse import quote
        sym = str(symbol).strip().upper()
        url = f"https://finance.yahoo.com/quote/{quote(sym, safe='')}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.5)

        price = ""
        for sel in ('span[data-testid="qsp-price"]', 'fin-streamer[data-field="regularMarketPrice"]', '[data-testid="quote-price"]'):
            el = self.page.locator(sel).first
            if el.count() > 0:
                txt = el.inner_text().strip()
                if txt:
                    price = txt.split("\n")[0].strip()
                    break

        if not price:
            from core.policy.challenge_detector import detect_page_challenge
            ch = detect_page_challenge(self.page)
            err = ch.reason if ch.detected else f"Could not extract live quote for {sym}"
            return BotResult(success=False, text=f"📈 {sym}: N/A", data={"symbol": sym, "price": "N/A"}, error=err, action="get_quote")

        return BotResult(
            success=True,
            text=f"📈 {sym}: {price}",
            data={"symbol": sym, "price": price},
            action="get_quote",
        )
