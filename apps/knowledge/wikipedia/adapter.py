"""
Wikipedia Production Automation Adapter
Provides full-capability browser automation for https://www.wikipedia.org across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.knowledge.wikipedia.selectors import WIKIPEDIA_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.wikipedia")


class WikipediaBot(BaseWebAppBot):
    """Production automation adapter for Wikipedia."""

    app_id = "wikipedia"
    app_name = "Wikipedia"
    category = "knowledge"
    default_url = "https://www.wikipedia.org/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, WIKIPEDIA_SELECTORS["auth_indicators"], timeout_ms=1000, element_key="wikipedia_auth_indicators")
        has_user = auth_indicator is not None and auth_indicator.count() > 0

        # Wikipedia is 100% accessible publicly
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
            print("   Log in if desired, or press Enter to continue as Guest...")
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

        if action in ("search", "read_article", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_article(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search_article(self, query: str) -> BotResult:
        """Searches Wikipedia and extracts the article lead paragraphs."""
        url = f"https://en.wikipedia.org/wiki/Special:Search?search={quote_plus(str(query))}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.0)

        # Get article title
        h1 = self.page.locator("h1#firstHeading").first
        title = h1.inner_text().strip() if h1.count() > 0 else query

        # Get first 3 lead paragraphs (keep short intros like "Python may refer to:")
        paras = self.page.locator("div#mw-content-text p").all()
        clean_paras = []
        for p in paras:
            txt = p.inner_text().strip()
            if txt and len(txt) > 15:
                clean_paras.append(txt)
            if len(clean_paras) >= 3:
                break

        # On disambiguation pages (e.g. "Python"), include direct top-level entries only (avoid nested duplicates)
        is_disambig = bool(clean_paras and "may refer to" in clean_paras[0].lower())
        if not clean_paras or is_disambig:
            raw_items = self.page.evaluate("""() => {
                const out = [];
                for (const li of document.querySelectorAll('div.mw-parser-output > ul > li')) {
                    const clone = li.cloneNode(true);
                    clone.querySelectorAll('ul').forEach(u => u.remove());
                    const txt = (clone.innerText || '').replace(/\\s+/g, ' ').trim();
                    if (txt.length > 3) out.push(txt.slice(0, 180));
                    if (out.length >= 6) break;
                }
                return out;
            }""")
            if raw_items:
                clean_paras.append("\n".join(f"- {item}" for item in raw_items))

        full_body = "\n\n".join(clean_paras)
        return BotResult(
            success=True,
            text=f"# {title}\n\n{full_body}" if full_body else f"# {title}",
            data={"title": title, "url": self.page.url, "summary": full_body, "disambiguation": is_disambig},
            action="search",
        )
