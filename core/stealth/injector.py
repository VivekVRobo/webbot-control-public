"""
Opt-In Browser Session Consistency Helper
Provides an explicit opt-in Playwright init script that normalizes the `navigator.webdriver`
property for user-owned automation sessions. Disabled by default (`stealth=False`).

This project never spoofs browser plugins, permissions, languages, or User-Agent strings,
and never solves or bypasses CAPTCHAs, Cloudflare Turnstile, WAF checkpoints, passkeys, or 2FA.
See `core/policy/challenge_detector.py` for detect-and-pause human handoff.
"""
from __future__ import annotations

import logging

from playwright.sync_api import BrowserContext, Page

log = logging.getLogger("core.stealth")

SESSION_CONSISTENCY_JS = r"""
(() => {
    try {
        const proto = Object.getPrototypeOf(navigator) || Navigator.prototype;
        if (proto) {
            Object.defineProperty(proto, 'webdriver', {
                get: () => undefined,
                configurable: true,
                enumerable: true,
            });
        }
    } catch (e) {}
})();
"""

# Backwards-compatible alias for callers referencing the old constant name.
STEALTH_EVASION_JS = SESSION_CONSISTENCY_JS


class StealthInjector:
    """Opt-in session consistency helper for Playwright contexts and pages."""

    @staticmethod
    def apply_to_context(context: BrowserContext) -> None:
        """Applies minimal opt-in init script to new documents in the given context."""
        try:
            context.add_init_script(SESSION_CONSISTENCY_JS)
            log.debug("SESSION_CONSISTENCY_APPLIED_TO_CONTEXT")
        except Exception as exc:  # noqa: BLE001
            log.warning("SESSION_CONSISTENCY_INIT_FAILED error=%r", exc)

    @staticmethod
    def apply_to_page(page: Page) -> None:
        """Applies minimal opt-in init script to an individual page."""
        try:
            page.add_init_script(SESSION_CONSISTENCY_JS)
            log.debug("SESSION_CONSISTENCY_APPLIED_TO_PAGE")
        except Exception as exc:  # noqa: BLE001
            log.warning("SESSION_CONSISTENCY_PAGE_INIT_FAILED error=%r", exc)
