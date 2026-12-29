"""
eBay Production Automation Adapter
Provides full-capability browser automation for https://www.ebay.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.commerce.ebay.selectors import EBAY_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.ebay")


class EbayBot(BaseWebAppBot):
    """Production automation adapter for eBay."""

    app_id = "ebay"
    app_name = "eBay"
    category = "commerce"
    default_url = "https://www.ebay.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, EBAY_SELECTORS["auth_indicators"], timeout_ms=1000, element_key="ebay_auth_indicators")
        has_acc = False
        if auth_indicator and auth_indicator.count() > 0:
            txt = auth_indicator.first.inner_text().strip()
            if "Hi " in txt:
                has_acc = True

        return HealthStatus(
            ok=True,
            browser_alive=True,
            authenticated=has_acc,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_account": has_acc,
                "is_guest_mode": not has_acc,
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
            print("   Please sign in to eBay in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying eBay session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ eBay verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("search_products", "search", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_products(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search_products(self, query: str) -> BotResult:
        """Searches products on eBay."""
        search_in, _ = locators.find(self.page, EBAY_SELECTORS["search_input"], timeout_ms=3000, element_key="ebay_search_input")
        if not search_in:
            url = f"https://www.ebay.com/sch/i.html?_nkw={quote_plus(str(query))}"
            self.page.goto(url, wait_until="domcontentloaded")
        else:
            search_in.click()
            HumanMovement.type_text(search_in, query)
            self.page.keyboard.press("Enter")

        time.sleep(2.5)

        items = []
        item_els = self.page.locator('li.s-item').all()
        for it in item_els[:10]:
            try:
                title_el = it.locator('span[role="heading"], div.s-item__title').first
                title = title_el.inner_text().strip() if title_el.count() > 0 else ""
                price_el = it.locator('span.s-item__price').first
                price = price_el.inner_text().strip() if price_el.count() > 0 else ""
                if title and "Shop on eBay" not in title:
                    items.append({"title": title[:70], "price": price})
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        lines = [f"Found {len(items)} eBay products for '{query}':"]
        for i in items:
            lines.append(f"  🛍️ {i['title']} ({i['price']})")

        if not items:
            from core.policy.challenge_detector import detect_page_challenge
            ch = detect_page_challenge(self.page)
            err = ch.reason if ch.detected else f"No eBay products extracted (page title: {self.page.title()!r})"
            return BotResult(success=False, text="\n".join(lines), data={"products": [], "query": query}, error=err, action="search_products")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"products": items, "query": query},
            action="search_products",
        )
