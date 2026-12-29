"""Safe generic cookie-consent / promo-overlay dismissal helper (strictly excludes auth, CAPTCHA, and destructive dialogs)."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

from playwright.sync_api import Page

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


def dismiss_blocking_overlays(page: Page, *, max_attempts: int = 2) -> OverlayDismissResult:
    """Attempts safe dismissal of visible cookie/consent/promo overlays without touching auth, CAPTCHA, or destructive dialogs."""
    actions: list[str] = []
    skipped_sensitive = 0

    for _ in range(max_attempts):
        clicked_this_round = False
        best_candidate: tuple[int, Any, str] | None = None

        for container_sel in _CONSENT_CONTAINERS:
            try:
                containers = page.locator(container_sel)
                c_count = min(containers.count(), 4)
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

            for ci in range(c_count):
                cont = containers.nth(ci)
                try:
                    if not cont.is_visible(timeout=200):
                        continue
                    c_text = (cont.inner_text(timeout=300) or "").strip()
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Skipping item after error: %r", _exc)
                    continue

                if _is_sensitive_dialog(c_text):
                    skipped_sensitive += 1
                    continue

                # Skip containers that house a CAPTCHA iframe
                try:
                    has_captcha_frame = cont.locator('iframe[src*="captcha" i], iframe[src*="turnstile" i]').count() > 0
                    if has_captcha_frame:
                        skipped_sensitive += 1
                        continue
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Ignored error: %r", _exc)

                # Inspect candidate buttons inside the container
                try:
                    btns = cont.locator('button, a[role="button"], [role="button"], input[type="button"]')
                    b_count = min(btns.count(), 20)
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Skipping item after error: %r", _exc)
                    continue

                for bi in range(b_count):
                    btn = btns.nth(bi)
                    try:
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
                    except Exception as _exc:  # noqa: BLE001
                        log.debug("Skipping item after error: %r", _exc)
                        continue

        if best_candidate is not None:
            _prio, btn, label = best_candidate
            try:
                btn.click(timeout=1500)
                page.wait_for_timeout(250)
                actions.append(f"clicked:{label[:30]}")
                clicked_this_round = True
            except Exception as exc:  # noqa: BLE001
                log.debug("OVERLAY_BTN_CLICK_FAILED label=%r error=%r", label, exc)

        if not clicked_this_round:
            break

    return OverlayDismissResult(
        dismissed=bool(actions),
        count=len(actions),
        actions=actions,
        skipped_sensitive=skipped_sensitive,
    )
