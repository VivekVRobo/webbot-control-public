"""
CoinGecko Production Automation Adapter
Provides full-capability browser automation for https://www.coingecko.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
from typing import ClassVar

from apps.commerce.coingecko.selectors import COINGECKO_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.coingecko")


class CoinGeckoBot(BaseWebAppBot):
    """Production automation adapter for CoinGecko."""

    app_id = "coingecko"
    app_name = "CoinGecko"
    category = "commerce"
    default_url = "https://www.coingecko.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, COINGECKO_SELECTORS["auth_indicators"], timeout_ms=1000, element_key="coingecko_auth_indicators")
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

        if action in ("top_cryptos", "prices", "list", "read"):
            return self._top_cryptos()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _top_cryptos(self) -> BotResult:
        """Reads top cryptocurrencies and prices."""
        rows = self.page.locator("table tbody tr").all()
        cryptos = []
        for r in rows[:10]:
            try:
                name_el = r.locator('a[data-coin-id], div.tw-font-bold').first
                name = name_el.inner_text().strip().split("\n")[0] if name_el.count() > 0 else ""
                price_el = r.locator('span[data-price-target="price"]').first
                price = price_el.inner_text().strip() if price_el.count() > 0 else ""
                if name and price:
                    cryptos.append(f"{name}: {price}")
                elif name:
                    cryptos.append(name)
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        lines = [f"Top {len(cryptos)} Cryptocurrencies on CoinGecko:"]
        for c in cryptos:
            lines.append(f"  🦎 {c}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"cryptos": cryptos},
            action="top_cryptos",
        )
