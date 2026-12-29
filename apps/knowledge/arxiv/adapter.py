"""
arXiv Production Automation Adapter
Provides full-capability browser automation for https://arxiv.org across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.knowledge.arxiv.selectors import ARXIV_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.arxiv")


class ArxivBot(BaseWebAppBot):
    """Production automation adapter for arXiv."""

    app_id = "arxiv"
    app_name = "arXiv"
    category = "knowledge"
    default_url = "https://arxiv.org/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        auth_indicator, _ = locators.find(self.page, ARXIV_SELECTORS["auth_indicators"], timeout_ms=800, element_key="arxiv_auth_indicators")
        has_user = auth_indicator is not None and auth_indicator.count() > 0

        # arXiv is openly accessible without login, so ok=True even in guest mode
        return HealthStatus(
            ok=True,
            browser_alive=True,
            authenticated=has_user,
            active_url=self.page.url,
            app_id=self.app_id,
            details={"is_open_access": True, "has_user": has_user, "is_guest_mode": not has_user},
        )

    def authenticate(self, manual: bool = True) -> bool:
        return True

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("search", "search_papers", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_papers(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search_papers(self, query: str) -> BotResult:
        """Searches arXiv research papers."""
        url = f"https://arxiv.org/search/?query={quote_plus(str(query))}&searchtype=all&source=header"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.0)

        results = []
        paper_els = self.page.locator("li.arxiv-result").all()
        for p in paper_els[:10]:
            try:
                title_el = p.locator("p.title").first
                title = title_el.inner_text().strip() if title_el.count() > 0 else "Paper"
                pdf_el = p.locator('a[href*="/pdf/"]').first
                pdf_url = pdf_el.get_attribute("href") or ""
                results.append({"title": title, "pdf": pdf_url})
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        lines = [f"Found {len(results)} arXiv papers for '{query}':"]
        for r in results:
            lines.append(f"  📄 {r['title']} ({r['pdf']})")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"papers": results, "query": query},
            action="search_papers",
        )
