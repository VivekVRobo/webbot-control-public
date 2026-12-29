"""
Hugging Face Production Automation Adapter
Provides full-capability browser automation for https://huggingface.co across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar
from urllib.parse import quote_plus

from apps.developer.huggingface.selectors import HUGGINGFACE_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.huggingface")


class HuggingFaceBot(BaseWebAppBot):
    """Production automation adapter for Hugging Face."""

    app_id = "huggingface"
    app_name = "Hugging Face"
    category = "developer"
    default_url = "https://huggingface.co/models"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.CODE_SEARCH,
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, HUGGINGFACE_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="huggingface_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, HUGGINGFACE_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="huggingface_auth_indicators")
        has_user = auth_indicator is not None and auth_indicator.count() > 0

        # Hugging Face models/datasets can be searched openly
        authenticated = (not is_login) and has_user

        return HealthStatus(
            ok=True,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_user": has_user,
                "is_login_page": is_login,
                "is_guest_mode": (not is_login) and (not has_user),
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
            print("   Please sign in to Hugging Face in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Hugging Face session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Hugging Face verified at {status.active_url}")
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

        if action in ("search_models", "search", "query"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_models(query)

        elif action in ("search_datasets", "datasets"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_datasets(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _search_models(self, query: str) -> BotResult:
        """Searches Hugging Face models."""
        url = f"https://huggingface.co/models?search={quote_plus(str(query))}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.0)

        model_cards = self.page.locator('article.overview-card-wrapper, a[href^="/"]:has(header)').all()
        models = []
        for m in model_cards[:15]:
            txt = m.inner_text().strip().split("\n")[0]
            href = m.get_attribute("href") or ""
            if txt and "/" in txt:
                models.append({"name": txt, "url": f"https://huggingface.co{href}" if href else ""})

        lines = [f"Found {len(models)} Hugging Face models for '{query}':"]
        for md in models:
            lines.append(f"  🤖 {md['name']}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"models": models, "query": query},
            action="search_models",
        )

    def _search_datasets(self, query: str) -> BotResult:
        """Searches Hugging Face datasets."""
        url = f"https://huggingface.co/datasets?search={quote_plus(str(query))}"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.0)

        ds_cards = self.page.locator('article.overview-card-wrapper, a[href^="/"]:has(header)').all()
        datasets = []
        for d in ds_cards[:15]:
            txt = d.inner_text().strip().split("\n")[0]
            if txt:
                datasets.append(txt)

        lines = [f"Found {len(datasets)} datasets for '{query}':"]
        for ds in datasets:
            lines.append(f"  📊 {ds}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"datasets": datasets, "query": query},
            action="search_datasets",
        )
