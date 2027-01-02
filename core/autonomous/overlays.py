"""Safe generic cookie-consent / promo-overlay dismissal helper (strictly excludes auth, CAPTCHA, and destructive dialogs)."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from playwright.sync_api import Locator, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from core.errors import PLAYWRIGHT_ERRORS, PLAYWRIGHT_LIFECYCLE_ERRORS

log = logging.getLogger("core.autonomous.overlays")

# Known consent / promo / modal containers (CSS selectors)
_CONSENT_CONTAINERS = (
    "#onetrust-banner-sdk",
    "#CybotCookiebotDialog",
    "#didomi-notice",
    ".qc-cmp2-container",
    '[id*="cookie" i][role="dialog"]',
    '[class*="cookie" i][role="dialog"]',
    '[id*="consent" i]',
    '[class*="cookie-banner" i]',
    '[class*="consent-banner" i]',
    '[role="dialog"][aria-modal="true"]',
    '[role="alertdialog"]',
)

# Priority order: prefer privacy-preserving reject/close over generic accept
_SAFE_DISMISS_PATTERNS = (
    re.compile(r"^(?:reject all|decline all|deny all|refuse all|do not accept)$", re.IGNORECASE),
    re.compile(r"^(?:only essential|essential only|necessary only|continue without accepting|use necessary cookies)$", re.IGNORECASE),
    re.compile(r"^(?:reject|decline|dismiss|no thanks|not now|maybe later|skip|got it|close)$", re.IGNORECASE),
    re.compile(r"^(?:accept all cookies|accept cookies|i understand)$", re.IGNORECASE),
)

# Hard safety guard: NEVER auto-dismiss dialogs containing these keywords!
_FORBIDDEN_DIALOG_RE = re.compile(
    r"(?:delete|remove account|confirm order|place order|checkout|pay\b|purchase|transfer|unsubscribe|"
    r"sign in|log in|password|two[- ]factor|2fa|otp|passkey|windows hello|security key|captcha|turnstile|verify you are human)",
    re.IGNORECASE,
)

# Hard safety guard: NEVER click buttons matching these labels!
_FORBIDDEN_BTN_RE = re.compile(
    r"(?:delete|remove|buy|pay|checkout|submit|confirm|send|publish|allow notifications|sign in|log in|subscribe|upgrade)",
    re.IGNORECASE,
)


@dataclass
class OverlayDismissResult:
    dismissed: bool
    count: int = 0
    actions: list[str] = field(default_factory=list)
    skipped_sensitive: int = 0


def _is_sensitive_dialog(text: str) -> bool:
    return bool(_FORBIDDEN_DIALOG_RE.search((text or "")[:1500]))


def _matches_safe_dismiss(label: str) -> int:
    """Returns priority index (0 = best) if label is a safe dismiss button, else -1."""
    clean = " ".join((label or "").strip().split())
    if not clean or len(clean) > 45:
        return -1
    if _FORBIDDEN_BTN_RE.search(clean):
        return -1
    # Symbol-only close buttons (×, ✕, X)
    if clean in ("×", "✕", "✖", "x", "X"):
        return 2
    for idx, pat in enumerate(_SAFE_DISMISS_PATTERNS):
        if pat.match(clean):
            return idx
    return -1


def _scan_overlays(page: Page) -> tuple[tuple[int, Locator, str] | None, int]:
    """Return the best choice only after all safety and label reads succeed."""
    best_candidate: tuple[int, Locator, str] | None = None
    skipped_sensitive = 0
    for container_sel in _CONSENT_CONTAINERS:
        containers = page.locator(container_sel)
        for ci in range(min(containers.count(), 4)):
            cont = containers.nth(ci)
            if not cont.is_visible(timeout=200):
                continue
            c_text = (cont.inner_text(timeout=300) or "").strip()
            if _is_sensitive_dialog(c_text):
                skipped_sensitive += 1
                continue

            if cont.locator('iframe[src*="captcha" i], iframe[src*="turnstile" i]').count():
                skipped_sensitive += 1
                continue

            btns = cont.locator('button, a[role="button"], [role="button"], input[type="button"]')
            for bi in range(min(btns.count(), 20)):
                btn = btns.nth(bi)
                if not btn.is_visible(timeout=150):
                    continue
                aria = (btn.get_attribute("aria-label", timeout=200) or "").strip()
                txt = (btn.inner_text(timeout=200) or "").strip()
                label = txt or aria
                prio = _matches_safe_dismiss(label)
                if prio < 0 and aria:
                    prio = _matches_safe_dismiss(aria)
                    label = aria
                if prio >= 0 and (best_candidate is None or prio < best_candidate[0]):
                    best_candidate = (prio, btn, label)

    return best_candidate, skipped_sensitive


def dismiss_blocking_overlays(page: Page, *, max_attempts: int = 2) -> OverlayDismissResult:
    """Attempt safe dismissal of overlays without touching auth, CAPTCHA, or destructive dialogs."""
    actions: list[str] = []
    skipped_sensitive = 0

    for _ in range(max_attempts):
        try:
            best_candidate, skipped = _scan_overlays(page)
        except PlaywrightTimeoutError as exc:
            # A missing label could be a higher-priority choice. Discard the whole scan.
            log.debug("Overlay inspection timed out: %r", exc)
            continue
        except PLAYWRIGHT_LIFECYCLE_ERRORS as exc:
            log.debug("Overlay inspection failed: %r", exc)
            break

        skipped_sensitive += skipped
        if best_candidate is None:
            break

        _prio, btn, label = best_candidate
        try:
            btn.click(timeout=1500)
            page.wait_for_timeout(250)
            actions.append(f"clicked:{label[:30]}")
        except PLAYWRIGHT_ERRORS as exc:
            # A click may already have taken effect. Never retry an uncertain action.
            log.debug("OVERLAY_BTN_CLICK_FAILED label=%r error=%r", label, exc)
            break

    return OverlayDismissResult(
        dismissed=bool(actions),
        count=len(actions),
        actions=actions,
        skipped_sensitive=skipped_sensitive,
    )
