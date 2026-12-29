from __future__ import annotations

import logging
import time
from enum import StrEnum
from typing import Any

from .recovery import AuthenticationRequired
from .selectors import ChatGPTSelectors, SelectorNotFound

log = logging.getLogger(__name__)


class SessionState(StrEnum):
    UNKNOWN = "UNKNOWN"
    AUTHENTICATING = "AUTHENTICATING"
    AUTHENTICATED = "AUTHENTICATED"
    EXPIRED = "EXPIRED"
    AUTH_REQUIRED = "AUTH_REQUIRED"


class SessionManager:
    def __init__(self, selectors: ChatGPTSelectors):
        self.selectors = selectors
        self.state = SessionState.UNKNOWN

    def open_chatgpt(self, page: Any) -> None:
        if hasattr(page, "is_closed") and page.is_closed():
            return
        last_err = None
        for attempt in range(4):
            try:
                page.goto("https://chatgpt.com/", wait_until="domcontentloaded", timeout=45000)
                return
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                time.sleep(2 * (attempt + 1))
        if last_err:
            raise last_err

    def is_authenticated(self, page: Any) -> bool:
        """
        Returns True ONLY if the user is authenticated into an OpenAI account.
        Returns False if the user is in anonymous guest mode or not logged in.
        """
        try:
            self.selectors.composer(page)
        except SelectorNotFound:
            self.state = SessionState.EXPIRED
            return False

        # If visible 'Log in' or 'Sign up' buttons exist, this is an unauthenticated guest session
        try:
            login_btn = page.locator('button:has-text("Log in"), button:has-text("Sign up"), a[href*="/login"]:has-text("Log in"), [data-testid="login-button"]').first
            if login_btn.count() > 0 and login_btn.is_visible():
                self.state = SessionState.AUTH_REQUIRED
                return False
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        # Check for presence of user profile / account menu / sidebar navigation in DOM
        try:
            profile_selectors = (
                '[aria-label*="profile menu" i]',
                '[aria-label*="user menu" i]',
                '[aria-label*="profile" i]',
                '[aria-label*="account" i]',
                '[data-testid="profile-button"]',
                '[data-testid="user-menu"]',
                'nav button:has-text("Loading profile")',
            )
            for s in profile_selectors:
                if page.locator(s).count() > 0:
                    self.state = SessionState.AUTHENTICATED
                    return True
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        # Secondary check: if nav has chat history sections ('Pinned', 'Recents', 'Library')
        try:
            if page.locator('nav button:has-text("Pinned"), nav button:has-text("Recents"), nav button:has-text("Library")').count() > 0:
                self.state = SessionState.AUTHENTICATED
                return True
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        # If absolutely no login/signup controls exist and composer exists, session is authenticated
        try:
            logins = page.locator('button:has-text("Log in"), button:has-text("Sign up"), a[href*="/login"]:has-text("Log in")')
            if logins.count() == 0:
                self.state = SessionState.AUTHENTICATED
                return True
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        self.state = SessionState.AUTH_REQUIRED
        return False

    def is_guest_mode(self, page: Any) -> bool:
        """Returns True if the page has an active prompt composer in anonymous guest mode."""
        try:
            self.selectors.composer(page)
            return not self.is_authenticated(page)
        except Exception:  # noqa: BLE001
            return False

    def require_authenticated(self, page: Any) -> None:
        if not self.is_authenticated(page):
            self.state = SessionState.AUTH_REQUIRED
            raise AuthenticationRequired("ChatGPT session is not authenticated")

    def bootstrap_manual_login(self, page: Any) -> None:
        self.open_chatgpt(page)
        if self.is_authenticated(page):
            return
        self.state = SessionState.AUTHENTICATING
        input("ChatGPT login is required in the isolated browser. Complete login, then press Enter here... ")
        # Give the UI a brief chance to finish navigation after the manual action.
        time.sleep(1)
        self.require_authenticated(page)

