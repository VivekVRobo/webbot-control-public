"""
Outlook Web Production Automation Adapter
Provides full-capability browser automation for https://outlook.live.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.communication.outlook.selectors import OUTLOOK_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.outlook")


class OutlookBot(BaseWebAppBot):
    """Production automation adapter for Outlook Web."""

    app_id = "outlook"
    app_name = "Outlook Web"
    category = "communication"
    default_url = "https://outlook.live.com/mail/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "login.live.com" in current_url or "login.microsoftonline.com" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, OUTLOOK_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="outlook_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, OUTLOOK_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="outlook_auth_indicators")
        has_acc = auth_indicator is not None and auth_indicator.count() > 0

        authenticated = (not is_login) and has_acc and ("outlook" in current_url)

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
            print("   Please sign in to Outlook in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying Outlook session readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Outlook verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("send_email", "compose", "send"):
            to = kwargs.get("to") or kwargs.get("recipient") or ""
            subject = kwargs.get("subject") or ""
            body = kwargs.get("body") or kwargs.get("text") or ""
            return self._send_email(to, subject, body)

        elif action in ("read_inbox", "inbox", "read"):
            return self._read_inbox()

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _send_email(self, to: str, subject: str, body: str) -> BotResult:
        """Composes and sends an email in Outlook."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot send email: Outlook is not authenticated. Run 'python bot.py outlook login' first.",
                action="send_email",
            )

        if not to:
            return BotResult(success=False, error="Recipient 'to' email address is required.", action="send_email")

        new_btn, _ = locators.find(self.page, OUTLOOK_SELECTORS["new_mail_button"], timeout_ms=3000, element_key="outlook_new_mail_button")
        if not new_btn:
            return BotResult(success=False, error="Could not locate 'New mail' button.", action="send_email")

        new_btn.click()
        time.sleep(1.0)

        to_in, _ = locators.find(self.page, OUTLOOK_SELECTORS["to_input"], timeout_ms=2500, element_key="outlook_to_input")
        if to_in:
            to_in.click()
            HumanMovement.type_text(to_in, to)
            self.page.keyboard.press("Enter")
            time.sleep(0.3)

        if subject:
            subj_in, _ = locators.find(self.page, OUTLOOK_SELECTORS["subject_input"], timeout_ms=2000, element_key="outlook_subject_input")
            if subj_in:
                subj_in.click()
                HumanMovement.type_text(subj_in, subject)
                time.sleep(0.3)

        if body:
            body_in, _ = locators.find(self.page, OUTLOOK_SELECTORS["body_editor"], timeout_ms=2000, element_key="outlook_body_editor")
            if body_in:
                body_in.click()
                HumanMovement.type_text(body_in, body)
                time.sleep(0.5)

        send_btn, _ = locators.find(self.page, OUTLOOK_SELECTORS["send_button"], timeout_ms=2000, element_key="outlook_send_button")
        if send_btn:
            send_btn.click()
            time.sleep(1.5)

        return BotResult(
            success=True,
            text=f"✅ Dispatched Outlook email to '{to}' with subject '{subject}'",
            data={"to": to, "subject": subject},
            action="send_email",
        )

    def _read_inbox(self) -> BotResult:
        """Reads recent inbox emails."""
        row_els = self.page.locator('div[data-testid="mail-list-item"], div[role="option"]').all()
        emails = []
        for r in row_els[:10]:
            txt = r.inner_text().strip().split("\n")[0]
            if txt and txt not in emails:
                emails.append(txt)

        lines = [f"Found {len(emails)} Outlook emails:"]
        for em in emails:
            lines.append(f"  ✉️ {em}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"emails": emails},
            action="read_inbox",
        )
