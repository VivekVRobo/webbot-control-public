"""
Google Keep Production Automation Adapter
Provides full-capability browser automation for https://keep.google.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.productivity.google_keep.selectors import KEEP_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.google_keep")


class GoogleKeepBot(BaseWebAppBot):
    """Production automation adapter for Google Keep."""

    app_id = "google_keep"
    app_name = "Google Keep"
    category = "productivity"
    default_url = "https://keep.google.com/"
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
            login_marker, _ = locators.find(self.page, KEEP_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="google_keep_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, KEEP_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="google_keep_auth_indicators")
        has_acc = auth_indicator is not None and auth_indicator.count() > 0

        authenticated = (not is_login) and has_acc and ("keep.google.com" in current_url)

        return HealthStatus(
            ok=authenticated,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_account": has_acc,
                "is_login_page": is_login,
                "is_guest_mode": (not is_login) and (not has_acc),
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
            print("   Please sign in to Google Keep in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Google Keep session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Google Keep verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("create_note", "create", "new"):
            text = kwargs.get("text") or kwargs.get("note") or kwargs.get("title") or kwargs.get("payload") or ""
            return self._create_note(text)

        elif action in ("list_notes", "notes", "list"):
            return self._list_notes()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _create_note(self, text: str) -> BotResult:
        """Takes a note in Google Keep."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot create note: Google Keep is not authenticated. Run 'python bot.py google_keep login' first.",
                action="create_note",
            )

        creator, _ = locators.find(self.page, KEEP_SELECTORS["note_creator"], timeout_ms=3000, element_key="google_keep_note_creator")
        if not creator:
            return BotResult(success=False, error="Could not locate 'Take a note' field.", action="create_note")

        creator.click()
        time.sleep(0.5)

        note_in = self.page.locator('div[contenteditable="true"][aria-label="Take a note…"], div.notelist-item div[role="textbox"]').first
        if note_in.count() > 0:
            note_in.click()
            HumanMovement.type_text(note_in, text)
            time.sleep(0.5)

        close_btn = self.page.locator('div[role="button"]:has-text("Close")').first
        if close_btn.count() > 0:
            close_btn.click()
            time.sleep(1.0)

        return BotResult(
            success=True,
            text=f"✅ Created Google Keep note: '{text[:50]}...'",
            data={"text": text},
            action="create_note",
        )

    def _list_notes(self) -> BotResult:
        """Reads recent notes."""
        note_els = self.page.locator('div[role="listitem"]').all()
        notes = []
        for n in note_els[:15]:
            txt = n.inner_text().strip().split("\n")[0]
            if txt and txt not in notes:
                notes.append(txt)

        lines = [f"Found {len(notes)} Google Keep notes:"]
        for nt in notes:
            lines.append(f"  📌 {nt}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"notes": notes},
            action="list_notes",
        )
