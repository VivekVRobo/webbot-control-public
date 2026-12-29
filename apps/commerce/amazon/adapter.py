"""
Amazon Production Automation Adapter
Provides full-capability browser automation for https://www.amazon.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.commerce.amazon.selectors import AMAZON_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.amazon")


class AmazonBot(BaseWebAppBot):
    """Production automation adapter for Amazon."""

    app_id = "amazon"
    app_name = "Amazon"
    category = "commerce"
    default_url = "https://www.amazon.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, AMAZON_SELECTORS["auth_indicators"], timeout_ms=1000, element_key="amazon_auth_indicators")
        has_account = auth_indicator is not None and auth_indicator.count() > 0

        # Amazon is openly searchable in guest mode
        return HealthStatus(
            ok=True,
            browser_alive=True,
            authenticated=has_account,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_account": has_account,
                "is_guest_mode": not has_account,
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
            print("   Please sign in to Amazon in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Amazon session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Amazon verified at {status.active_url}")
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

        elif action in ("view_cart", "cart"):
            return self._view_cart()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search_products(self, query: str) -> BotResult:
        """Searches products on Amazon."""
        search_in, _ = locators.find(self.page, AMAZON_SELECTORS["search_input"], timeout_ms=3000, element_key="amazon_search_input")
        if not search_in:
            url = f"https://www.amazon.com/s?k={quote_plus(str(query))}"
            self.page.goto(url, wait_until="domcontentloaded")
        else:
            search_in.click()
            HumanMovement.type_text(search_in, query)
            time.sleep(0.3)
            self.page.keyboard.press("Enter")

        time.sleep(2.5)

        items = []
        prod_els = self.page.locator('div[data-component-type="s-search-result"]').all()
        for p in prod_els[:10]:
            try:
                title_el = p.locator("h2 a span").first
                title = title_el.inner_text().strip() if title_el.count() > 0 else ""
                price_el = p.locator("span.a-price-whole").first
                price = price_el.inner_text().strip() if price_el.count() > 0 else ""
                if title:
                    items.append({"title": title[:70], "price": f"${price}" if price else "N/A"})
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        lines = [f"Found {len(items)} Amazon products for '{query}':"]
        for it in items:
            lines.append(f"  🛒 {it['title']} ({it['price']})")

        if not items:
            from core.policy.challenge_detector import detect_page_challenge
            ch = detect_page_challenge(self.page)
            err = ch.reason if ch.detected else f"No Amazon products extracted (title: {self.page.title()!r})"
            return BotResult(success=False, text="\n".join(lines), data={"products": [], "query": query}, error=err, action="search_products")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"products": items, "query": query},
            action="search_products",
        )

    def _view_cart(self) -> BotResult:
        """Navigates to Amazon cart."""
        self.page.goto("https://www.amazon.com/gp/cart/view.html", wait_until="domcontentloaded")
        time.sleep(2.0)
        count_el = self.page.locator("span#nav-cart-count").first
        count = count_el.inner_text().strip() if count_el.count() > 0 else "0"

        return BotResult(
            success=True,
            text=f"Cart has {count} item(s) (URL: {self.page.url})",
            data={"cart_count": count, "url": self.page.url},
            action="view_cart",
        )
