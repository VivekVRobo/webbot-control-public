"""
Google Sheets Production Automation Adapter
Provides full-capability browser automation for https://docs.google.com/spreadsheets across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.productivity.google_sheets.selectors import SHEETS_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.google_sheets")


class GoogleSheetsBot(BaseWebAppBot):
    """Production automation adapter for Google Sheets."""

    app_id = "google_sheets"
    app_name = "Google Sheets"
    category = "productivity"
    default_url = "https://docs.google.com/spreadsheets/u/0/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "accounts.google.com" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, SHEETS_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="google_sheets_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, SHEETS_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="google_sheets_auth_indicators")
        has_account = auth_indicator is not None and auth_indicator.count() > 0

        authenticated = (not is_login) and has_account and ("docs.google.com" in current_url)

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
            print("   Please complete Google login in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Google Sheets session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Google Sheets verified at {status.active_url}")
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

        if action in ("create_sheet", "create", "new"):
            title = kwargs.get("title") or kwargs.get("payload") or "Untitled Spreadsheet"
            return self._create_sheet(title)

        elif action in ("list_sheets", "list", "sheets"):
            return self._list_sheets()

        elif action in ("search_sheets", "search"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_sheets(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _create_sheet(self, title: str) -> BotResult:
        """Creates a new blank Google Spreadsheet."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot create sheet: Google Sheets is not authenticated. Run 'python bot.py google_sheets login' first.",
                action="create_sheet",
            )

        blank_btn, _ = locators.find(self.page, SHEETS_SELECTORS["create_blank_sheet"], timeout_ms=4000, element_key="google_sheets_create_blank_sheet")
        if blank_btn:
            blank_btn.click()
        else:
            self.page.goto("https://docs.google.com/spreadsheets/create", wait_until="domcontentloaded")

        time.sleep(3.0)

        if title:
            title_input, _ = locators.find(self.page, SHEETS_SELECTORS["sheet_title"], timeout_ms=3000, element_key="google_sheets_sheet_title")
            if title_input:
                title_input.click()
                time.sleep(0.3)
                self.page.keyboard.press("Control+A")
                HumanMovement.type_text(title_input, title)
                self.page.keyboard.press("Enter")
                time.sleep(0.5)

        new_url = self.page.url
        return BotResult(
            success=True,
            text=f"✅ Created Google Sheet '{title}' at {new_url}",
            data={"title": title, "url": new_url},
            action="create_sheet",
        )

    def _list_sheets(self) -> BotResult:
        """Lists recent spreadsheets from Google Sheets home."""
        sheet_els = self.page.locator('div.docs-homescreen-grid-item, div[role="listitem"]').all()
        sheets = []
        for s in sheet_els[:15]:
            title = s.get_attribute("aria-label") or s.inner_text().strip().split("\n")[0]
            if title and "Blank" not in title and "Template" not in title:
                sheets.append(title)

        lines = [f"Found {len(sheets)} recent Google Sheets:"]
        for item in sheets:
            lines.append(f"  📊 {item}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"sheets": sheets},
            action="list_sheets",
        )

    def _search_sheets(self, query: str) -> BotResult:
        """Searches spreadsheets by query."""
        search_in, _ = locators.find(self.page, SHEETS_SELECTORS["search_input"], timeout_ms=2000, element_key="google_sheets_search_input")
        if not search_in:
            return BotResult(success=False, error="Could not locate search bar.", action="search_sheets")

        search_in.click()
        HumanMovement.type_text(search_in, query)
        self.page.keyboard.press("Enter")
        time.sleep(2.0)

        return self._list_sheets()
