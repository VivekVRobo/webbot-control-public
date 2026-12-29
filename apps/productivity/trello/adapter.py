"""
Trello Production Automation Adapter
Provides full-capability browser automation for https://trello.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.productivity.trello.selectors import TRELLO_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.trello")


class TrelloBot(BaseWebAppBot):
    """Production automation adapter for Trello."""

    app_id = "trello"
    app_name = "Trello"
    category = "productivity"
    default_url = "https://trello.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.ISSUE_TRACKING,
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url or "/signup" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, TRELLO_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="trello_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, TRELLO_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="trello_auth_indicators")
        has_nav = auth_indicator is not None and auth_indicator.count() > 0

        authenticated = (not is_login) and has_nav

        return HealthStatus(
            ok=authenticated,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_nav": has_nav,
                "is_login_page": is_login,
                "is_guest_mode": (not is_login) and (not has_nav),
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
            print("   Please sign in to Trello in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Trello session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Trello verified at {status.active_url}")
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

        if action in ("create_card", "add_card", "create"):
            title = kwargs.get("title") or kwargs.get("name") or kwargs.get("payload") or ""
            return self._create_card(title)

        elif action in ("list_boards", "boards", "list"):
            return self._list_boards()

        elif action in ("read_cards", "cards"):
            return self._read_cards()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _create_card(self, title: str) -> BotResult:
        """Adds a new card to the current board's first list."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot add card: Trello is not authenticated. Run 'python bot.py trello login' first.",
                action="create_card",
            )

        if not title:
            return BotResult(success=False, error="Card title cannot be empty.", action="create_card")

        add_btn, _ = locators.find(self.page, TRELLO_SELECTORS["add_card_button"], timeout_ms=3000, element_key="trello_add_card_button")
        if not add_btn:
            return BotResult(success=False, error="Could not locate 'Add a card' button on current board.", action="create_card")

        add_btn.click()
        time.sleep(0.5)

        title_input, _ = locators.find(self.page, TRELLO_SELECTORS["card_title_input"], timeout_ms=2000, element_key="trello_card_title_input")
        if not title_input:
            return BotResult(success=False, error="Could not locate card composer textarea.", action="create_card")

        title_input.click()
        HumanMovement.type_text(title_input, title)
        time.sleep(0.3)

        submit_btn, _ = locators.find(self.page, TRELLO_SELECTORS["card_submit"], timeout_ms=2000, element_key="trello_card_submit")
        if submit_btn:
            submit_btn.click()
        else:
            self.page.keyboard.press("Enter")

        time.sleep(1.0)
        return BotResult(
            success=True,
            text=f"✅ Added Trello card '{title}'",
            data={"title": title},
            action="create_card",
        )

    def _list_boards(self) -> BotResult:
        """Lists boards on Trello home."""
        board_els = self.page.locator('a[data-testid="board-tile"], div.board-tile').all()
        boards = []
        for b in board_els:
            name = b.inner_text().strip().split("\n")[0]
            href = b.get_attribute("href") or ""
            if name:
                boards.append({"name": name, "url": f"https://trello.com{href}" if href else ""})

        lines = [f"Found {len(boards)} Trello boards:"]
        for bd in boards:
            lines.append(f"  📋 {bd['name']}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"boards": boards},
            action="list_boards",
        )

    def _read_cards(self) -> BotResult:
        """Reads card names on active board."""
        card_els = self.page.locator('a[data-testid="trello-card"], a.list-card').all()
        cards = []
        for c in card_els:
            txt = c.inner_text().strip().split("\n")[0]
            if txt:
                cards.append(txt)

        lines = [f"Found {len(cards)} cards on active board:"]
        for crd in cards:
            lines.append(f"  • {crd}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"cards": cards},
            action="read_cards",
        )
