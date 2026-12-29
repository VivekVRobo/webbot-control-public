"""
Gmail Production Automation Adapter
Provides full-capability browser automation for Gmail across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.communication.gmail.selectors import GMAIL_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.gmail")


class GmailBot(BaseWebAppBot):
    """Production automation adapter for Gmail."""

    app_id = "gmail"
    app_name = "Gmail"
    category = "communication"
    default_url = "https://mail.google.com/mail/u/0/#inbox"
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
            login_marker, _ = locators.find(self.page, GMAIL_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="gmail_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, GMAIL_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="gmail_auth_indicators")
        has_account = auth_indicator is not None and auth_indicator.count() > 0

        authenticated = (not is_login) and has_account and ("mail.google.com" in current_url)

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

            print("⏳ Verifying Gmail session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Gmail verified at {status.active_url}")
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

        if action in ("send_email", "compose", "send"):
            to = kwargs.get("to") or kwargs.get("recipient") or ""
            subject = kwargs.get("subject") or ""
            body = kwargs.get("body") or kwargs.get("text") or kwargs.get("message") or ""
            return self._send_email(to, subject, body)

        elif action in ("read_inbox", "inbox", "read", "messages"):
            limit = int(kwargs.get("limit") or 10)
            return self._read_inbox(limit)

        elif action in ("search_inbox", "search"):
            query = kwargs.get("query") or kwargs.get("q") or kwargs.get("payload") or ""
            return self._search_inbox(query)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _send_email(self, to: str, subject: str, body: str) -> BotResult:
        """Composes and sends an email via Gmail UI."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot send email: Gmail is not authenticated. Run 'python bot.py gmail login' first.",
                action="send_email",
            )

        if not to:
            return BotResult(success=False, error="Recipient 'to' email address is required.", action="send_email")

        # 1. Click Compose button
        compose_btn, _ = locators.find(self.page, GMAIL_SELECTORS["compose_button"], timeout_ms=3000, element_key="gmail_compose_button")
        if not compose_btn:
            return BotResult(success=False, error="Could not locate Compose button.", action="send_email")

        compose_btn.click()
        time.sleep(1.0)

        # 2. Enter Recipient
        recip_in, _ = locators.find(self.page, GMAIL_SELECTORS["recipient_input"], timeout_ms=3000, element_key="gmail_recipient_input")
        if not recip_in:
            return BotResult(success=False, error="Could not locate recipient input.", action="send_email")

        recip_in.click()
        HumanMovement.type_text(recip_in, to)
        self.page.keyboard.press("Enter")
        time.sleep(0.5)

        # 3. Enter Subject
        if subject:
            subj_in, _ = locators.find(self.page, GMAIL_SELECTORS["subject_input"], timeout_ms=2000, element_key="gmail_subject_input")
            if subj_in:
                subj_in.click()
                HumanMovement.type_text(subj_in, subject)
                time.sleep(0.3)

        # 4. Enter Body
        if body:
            body_in, _ = locators.find(self.page, GMAIL_SELECTORS["body_editor"], timeout_ms=2000, element_key="gmail_body_editor")
            if body_in:
                body_in.click()
                HumanMovement.type_text(body_in, body)
                time.sleep(0.5)

        # 5. Click Send
        send_btn, _ = locators.find(self.page, GMAIL_SELECTORS["send_button"], timeout_ms=2000, element_key="gmail_send_button")
        if not send_btn:
            return BotResult(success=False, error="Could not locate Send button.", action="send_email")

        send_btn.click()
        time.sleep(1.5)

        return BotResult(
            success=True,
            text=f"✅ Dispatched email to '{to}' with subject '{subject}'",
            data={"to": to, "subject": subject, "body": body},
            action="send_email",
        )

    def _read_inbox(self, limit: int = 10) -> BotResult:
        """Reads recent inbox email subjects and senders."""
        row_els = self.page.locator('tr.zA').all()
        emails = []
        for r in row_els[:limit]:
            try:
                sender_el = r.locator('span[email]').first
                sender = sender_el.inner_text().strip() if sender_el.count() > 0 else "Unknown"
                subj_el = r.locator('span.bqe, span.bog').first
                subj = subj_el.inner_text().strip() if subj_el.count() > 0 else "(no subject)"
                emails.append({"sender": sender, "subject": subj})
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        lines = [f"Found {len(emails)} emails in inbox:"]
        for e in emails:
            lines.append(f"  • [{e['sender']}] {e['subject']}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"emails": emails},
            action="read_inbox",
        )

    def _search_inbox(self, query: str) -> BotResult:
        """Searches inbox for query."""
        search_in, _ = locators.find(self.page, GMAIL_SELECTORS["search_input"], timeout_ms=2000, element_key="gmail_search_input")
        if not search_in:
            return BotResult(success=False, error="Could not find search bar in Gmail.", action="search_inbox")

        search_in.click()
        HumanMovement.type_text(search_in, query)
        self.page.keyboard.press("Enter")
        time.sleep(2.0)

        return self._read_inbox(limit=15)
