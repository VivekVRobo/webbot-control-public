"""
DATR Durability — Autonomous Diagnostic Reasoner
Deeply inspects the browser DOM, layout viewport, collision hitboxes,
framing hierarchy, and overlay structures to diagnose the exact root-cause
of any interaction or element failure.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, ClassVar

from playwright.sync_api import Locator, Page

from core.errors import DOM_PROBE_ERRORS, PLAYWRIGHT_LIFECYCLE_ERRORS

log = logging.getLogger("core.durability.reasoner")


class FailureReason(StrEnum):
    OBSCURED_BY_MODAL = "obscured_by_modal"
    OBSCURED_BY_COOKIE_BANNER = "obscured_by_cookie_banner"
    OBSCURED_BY_TOAST = "obscured_by_toast"
    OBSCURED_BY_BACKDROP = "obscured_by_backdrop"
    OBSCURED_BY_STICKY_HEADER = "obscured_by_sticky_header"
    POINTER_EVENTS_DISABLED = "pointer_events_disabled"
    OFFSCREEN_VIEWPORT = "offscreen_viewport"
    SCROLL_LOCKED = "scroll_locked"
    INSIDE_IFRAME = "inside_iframe"
    INSIDE_SHADOW_DOM = "inside_shadow_dom"
    DETACHED_OR_VIRTUAL_DOM_MUTATION = "detached_or_virtual_dom_mutation"
    ELEMENT_NOT_FOUND = "element_not_found"
    ELEMENT_DISABLED = "element_disabled"
    BOT_CHALLENGE_DETECTED = "bot_challenge_detected"
    RATE_LIMITED = "rate_limited"
    ERROR_PAGE_DETECTED = "error_page_detected"
    UNKNOWN = "unknown"


class RemediationStrategy(StrEnum):
    DISMISS_MODAL = "dismiss_modal"
    DISMISS_COOKIE_BANNER = "dismiss_cookie_banner"
    DISMISS_TOAST = "dismiss_toast"
    NEUTRALIZE_BACKDROP = "neutralize_backdrop"
    SCROLL_TO_CENTER = "scroll_to_center"
    UNLOCK_SCROLL = "unlock_scroll"
    PIERCE_IFRAME = "pierce_iframe"
    PIERCE_SHADOW_DOM = "pierce_shadow_dom"
    SYNTHETIC_JS_DISPATCH = "synthetic_js_dispatch"
    COORDINATE_CLICK = "coordinate_click"
    RE_QUERY_AFTER_HYDRATION = "re_query_after_hydration"
    SOLVE_CHALLENGE = "solve_challenge"
    BACKOFF_AND_WAIT = "backoff_and_wait"
    FALLBACK_HEURISTIC = "fallback_heuristic"


@dataclass
class DiagnosticReport:
    """Detailed root-cause diagnosis of why an interaction or element failed."""
    reason: FailureReason
    recommended_remediation: RemediationStrategy
    target_selector: str = ""
    blocking_element_selector: str = ""
    blocking_element_tag: str = ""
    blocking_element_text: str = ""
    frame_index: int = -1
    frame_url: str = ""
    coordinates: tuple[float, float] | None = None
    details: dict[str, Any] = field(default_factory=dict)
    confidence: float = 1.0


def _is_page_open(page: Any) -> bool:
    if not page:
        return False
    if hasattr(page, "is_closed"):
        try:
            return not page.is_closed()
        except PLAYWRIGHT_LIFECYCLE_ERRORS as _exc:
            log.debug("Ignored page.is_closed() error: %r", _exc)
            return False
    return True


class DiagnosticReasoner:
    """
    Autonomous engine that analyzes page layout, hitboxes, and DOM hierarchy
    to explain WHY an element interaction failed and prescribe exact remediation.
    """

    # Signatures for Cookie / GDPR banners
    COOKIE_KEYWORDS: ClassVar[list[str]] = [
        "cookie", "consent", "onetrust", "cookiebot", "klaro", "didomi",
        "usercentrics", "gdpr", "ccpa", "privacy-banner", "cookies"
    ]

    # Signatures for Bot Challenges / Captchas
    CHALLENGE_KEYWORDS: ClassVar[list[str]] = [
        "cloudflare", "turnstile", "cf-challenge", "challenges.cloudflare",
        "recaptcha", "hcaptcha", "arkose", "funcaptcha", "bot detection",
        "verify you are human", "just a moment"
    ]

    # Signatures for Rate Limits
    RATE_LIMIT_KEYWORDS: ClassVar[list[str]] = [
        "rate limit", "too many requests", "429", "try again in",
        "quota exceeded", "slow down", "unusual traffic"
    ]

    # Signatures for Error Pages / Missing Resources
    ERROR_PAGE_KEYWORDS: ClassVar[list[str]] = [
        "404 not found", "page not found", "this is not the web page you are looking for",
        "500 internal server error", "502 bad gateway", "503 service unavailable",
        "403 forbidden", "access denied", "something went wrong"
    ]

    @classmethod
    def diagnose_page_health(cls, page: Page) -> list[DiagnosticReport]:
        """
        Scans global page state for impediments (banners, challenges, overlays, error pages)
        preventing smooth user interaction.
        """
        reports: list[DiagnosticReport] = []
        if not _is_page_open(page) or not hasattr(page, "evaluate"):
            return reports

        try:
            # 1. Check for Bot Challenge
            page_text = page.evaluate("() => document.body ? document.body.innerText.slice(0, 3000).toLowerCase() : ''")
            title = page.title().lower() if hasattr(page, "title") else ""
            html_head = page.evaluate("() => document.head ? document.head.innerHTML.toLowerCase() : ''")

            for kw in cls.CHALLENGE_KEYWORDS:
                if kw in page_text or kw in title or kw in html_head:
                    reports.append(DiagnosticReport(
                        reason=FailureReason.BOT_CHALLENGE_DETECTED,
                        recommended_remediation=RemediationStrategy.SOLVE_CHALLENGE,
                        details={"keyword_matched": kw},
                        confidence=0.95,
                    ))
                    break

            # 2. Check for Rate Limit Banner
            for kw in cls.RATE_LIMIT_KEYWORDS:
                if kw in page_text:
                    reports.append(DiagnosticReport(
                        reason=FailureReason.RATE_LIMITED,
                        recommended_remediation=RemediationStrategy.BACKOFF_AND_WAIT,
                        details={"keyword_matched": kw},
                        confidence=0.90,
                    ))
                    break

            # 3. Check for 404 / 500 / Error Pages
            for kw in cls.ERROR_PAGE_KEYWORDS:
                if kw in title or kw in page_text:
                    reports.append(DiagnosticReport(
                        reason=FailureReason.ERROR_PAGE_DETECTED,
                        recommended_remediation=RemediationStrategy.FALLBACK_HEURISTIC,
                        details={"error_keyword_matched": kw},
                        confidence=0.95,
                    ))
                    break

            # 3. Check for Cookie Consent Banner
            cookie_banner = page.evaluate("""() => {
                const selectors = [
                    '#onetrust-banner-sdk',
                    '#onetrust-consent-sdk',
                    '#CybotCookiebotDialog',
                    '#qc-cmp2-container',
                    '[id*="cookie-banner" i]',
                    '[class*="cookie-banner" i]',
                    '[aria-label*="cookie" i]',
                    '[aria-label*="consent" i]',
                    'div[id*="consent" i]',
                    'div[class*="consent" i]'
                ];
                for (const sel of selectors) {
                    const el = document.querySelector(sel);
                    if (el && (el.offsetWidth > 0 || el.offsetHeight > 0)) {
                        return {
                            selector: sel,
                            tag: el.tagName.toLowerCase(),
                            text: (el.innerText || '').slice(0, 80)
                        };
                    }
                }
                return null;
            }""")
            if cookie_banner:
                reports.append(DiagnosticReport(
                    reason=FailureReason.OBSCURED_BY_COOKIE_BANNER,
                    recommended_remediation=RemediationStrategy.DISMISS_COOKIE_BANNER,
                    blocking_element_selector=cookie_banner["selector"],
                    blocking_element_tag=cookie_banner["tag"],
                    blocking_element_text=cookie_banner["text"],
                    details=cookie_banner,
                    confidence=0.98,
                ))

            # 4. Check for Active Modal Dialogs
            active_modal = page.evaluate("""() => {
                const modalSelectors = [
                    'dialog[open]',
                    '[role="dialog"]:not([aria-hidden="true"])',
                    '[role="alertdialog"]:not([aria-hidden="true"])',
                    '.modal.show',
                    '.modal.is-active',
                    '[aria-modal="true"]:not([style*="display: none"])',
                    'div[data-state="open"][role="dialog"]'
                ];
                for (const sel of modalSelectors) {
                    const el = document.querySelector(sel);
                    if (el && (el.offsetWidth > 0 || el.offsetHeight > 0)) {
                        return {
                            selector: sel,
                            tag: el.tagName.toLowerCase(),
                            text: (el.innerText || '').slice(0, 80)
                        };
                    }
                }
                return null;
            }""")
            if active_modal:
                reports.append(DiagnosticReport(
                    reason=FailureReason.OBSCURED_BY_MODAL,
                    recommended_remediation=RemediationStrategy.DISMISS_MODAL,
                    blocking_element_selector=active_modal["selector"],
                    blocking_element_tag=active_modal["tag"],
                    blocking_element_text=active_modal["text"],
                    details=active_modal,
                    confidence=0.95,
                ))

            # 5. Check for Scroll Lock on body/html
            scroll_locked = page.evaluate("""() => {
                const bStyle = window.getComputedStyle(document.body);
                const hStyle = window.getComputedStyle(document.documentElement);
                return (bStyle.overflow === 'hidden' || hStyle.overflow === 'hidden') &&
                       (document.body.scrollHeight > window.innerHeight);
            }""")
            if scroll_locked:
                reports.append(DiagnosticReport(
                    reason=FailureReason.SCROLL_LOCKED,
                    recommended_remediation=RemediationStrategy.UNLOCK_SCROLL,
                    confidence=0.85,
                ))

        except DOM_PROBE_ERRORS as exc:
            log.debug("PAGE_HEALTH_DIAGNOSIS_ERROR error=%r", exc)

        return reports

    @classmethod
    def diagnose_action_failure(
        cls,
        page: Page,
        target_selector_or_loc: str | Locator | None,
        action: str = "click",
        error: Exception | str | None = None,
    ) -> DiagnosticReport:
        """
        Deeply inspects why an action on a specific target failed.
        Evaluates collision hitboxes, styles, frames, and shadow roots.
        """
        selector_str = ""
        if isinstance(target_selector_or_loc, str):
            selector_str = target_selector_or_loc
        elif target_selector_or_loc is not None:
            # Try to extract string representation from Locator
            selector_str = str(target_selector_or_loc).replace("Locator@", "")

        err_msg = str(error).lower() if error else ""

        # Step 1: Pre-flight check global page impediments
        global_reports = cls.diagnose_page_health(page)
        for r in global_reports:
            # If a modal or cookie banner is blocking, that's likely the cause of interception
            if r.reason in (FailureReason.OBSCURED_BY_MODAL, FailureReason.OBSCURED_BY_COOKIE_BANNER):
                r.target_selector = selector_str
                return r

        # Step 2: In-depth DOM analysis of the target selector
        is_pw_pseudo = any(
            tok in selector_str
            for tok in (":has-text(", ":text(", ":text-is(", ":visible", ":nth-match(", ">>", "xpath=", "text=")
        )
        if selector_str and not is_pw_pseudo and _is_page_open(page) and hasattr(page, "evaluate"):
            try:
                analysis = page.evaluate("""(sel) => {
                    let el = null;
                    try {
                        el = document.querySelector(sel);
                    } catch (e) {
                        // Selector might be xpath or complex pseudo
                    }

                    // 1. Element not found in main document
                    if (!el) {
                        // Check if present inside any open shadow root (supporting nested shadow roots)
                        function findInShadow(root) {
                            if (!root) return false;
                            try {
                                if (root.querySelector(sel)) return true;
                            } catch (_) {}
                            const all = root.querySelectorAll('*');
                            for (const node of all) {
                                if (node.shadowRoot) {
                                    if (findInShadow(node.shadowRoot)) return true;
                                }
                            }
                            return false;
                        }
                        if (findInShadow(document)) {
                            return { found: false, insideShadow: true };
                        }
                        return { found: false, insideShadow: false };
                    }

                    // 2. Element exists in DOM
                    const style = window.getComputedStyle(el);
                    const rect = el.getBoundingClientRect();
                    const isVisible = (
                        style.display !== 'none' &&
                        style.visibility !== 'hidden' &&
                        parseFloat(style.opacity || '1') > 0 &&
                        rect.width > 0 &&
                        rect.height > 0
                    );

                    const isPointerDisabled = style.pointerEvents === 'none';
                    const isDisabled = el.disabled === true || el.getAttribute('aria-disabled') === 'true';

                    // Check if off-screen
                    const isOffscreen = (
                        rect.bottom < 0 ||
                        rect.right < 0 ||
                        rect.top > window.innerHeight ||
                        rect.left > window.innerWidth
                    );

                    // Check hit-box collision: elementFromPoint at center
                    let topElementInfo = null;
                    if (isVisible && !isOffscreen) {
                        const cx = Math.max(0, Math.min(window.innerWidth - 1, rect.left + rect.width / 2));
                        const cy = Math.max(0, Math.min(window.innerHeight - 1, rect.top + rect.height / 2));
                        const topEl = document.elementFromPoint(cx, cy);

                        if (topEl && topEl !== el && !el.contains(topEl)) {
                            topElementInfo = {
                                tag: topEl.tagName.toLowerCase(),
                                id: topEl.id || '',
                                className: String(topEl.className || ''),
                                text: (topEl.innerText || '').slice(0, 60),
                                role: topEl.getAttribute('role') || '',
                                isBackdrop: (
                                    String(topEl.className).includes('backdrop') ||
                                    String(topEl.className).includes('overlay') ||
                                    topEl.getAttribute('aria-hidden') === 'true'
                                )
                            };
                        }
                    }

                    return {
                        found: true,
                        isVisible,
                        isOffscreen,
                        isPointerDisabled,
                        isDisabled,
                        rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
                        center: { cx: rect.left + rect.width / 2, cy: rect.top + rect.height / 2 },
                        topElementInfo
                    };
                }""", selector_str)

                # Process analysis results
                if not analysis.get("found"):
                    if analysis.get("insideShadow"):
                        return DiagnosticReport(
                            reason=FailureReason.INSIDE_SHADOW_DOM,
                            recommended_remediation=RemediationStrategy.PIERCE_SHADOW_DOM,
                            target_selector=selector_str,
                            confidence=0.95,
                        )

                    # Check if present in nested iframes
                    frame_check = cls._check_iframes_for_selector(page, selector_str)
                    if frame_check:
                        return frame_check

                    # Virtual DOM detachment or non-existent
                    if "detached" in err_msg or "stale" in err_msg:
                        return DiagnosticReport(
                            reason=FailureReason.DETACHED_OR_VIRTUAL_DOM_MUTATION,
                            recommended_remediation=RemediationStrategy.RE_QUERY_AFTER_HYDRATION,
                            target_selector=selector_str,
                            confidence=0.90,
                        )

                    return DiagnosticReport(
                        reason=FailureReason.ELEMENT_NOT_FOUND,
                        recommended_remediation=RemediationStrategy.FALLBACK_HEURISTIC,
                        target_selector=selector_str,
                        confidence=0.85,
                    )

                # Element found: check physical and collision obstacles
                if analysis.get("isDisabled"):
                    return DiagnosticReport(
                        reason=FailureReason.ELEMENT_DISABLED,
                        recommended_remediation=RemediationStrategy.SYNTHETIC_JS_DISPATCH,
                        target_selector=selector_str,
                        confidence=0.90,
                    )

                if analysis.get("isPointerDisabled"):
                    return DiagnosticReport(
                        reason=FailureReason.POINTER_EVENTS_DISABLED,
                        recommended_remediation=RemediationStrategy.SYNTHETIC_JS_DISPATCH,
                        target_selector=selector_str,
                        confidence=0.95,
                    )

                top_info = analysis.get("topElementInfo")
                if top_info:
                    # Obscured by an overlapping element
                    if top_info.get("isBackdrop"):
                        return DiagnosticReport(
                            reason=FailureReason.OBSCURED_BY_BACKDROP,
                            recommended_remediation=RemediationStrategy.NEUTRALIZE_BACKDROP,
                            target_selector=selector_str,
                            blocking_element_tag=top_info.get("tag", ""),
                            blocking_element_selector=f".{top_info.get('className', '').split()[0]}" if top_info.get("className") else "",
                            blocking_element_text=top_info.get("text", ""),
                            coordinates=(analysis["center"]["cx"], analysis["center"]["cy"]),
                            details=top_info,
                            confidence=0.95,
                        )

                    text_lower = top_info.get("text", "").lower()
                    cls_lower = top_info.get("className", "").lower()
                    tag_lower = top_info.get("tag", "").lower()
                    id_lower = top_info.get("id", "").lower()

                    if any(k in text_lower or k in cls_lower for k in cls.COOKIE_KEYWORDS):
                        return DiagnosticReport(
                            reason=FailureReason.OBSCURED_BY_COOKIE_BANNER,
                            recommended_remediation=RemediationStrategy.DISMISS_COOKIE_BANNER,
                            target_selector=selector_str,
                            blocking_element_tag=top_info.get("tag", ""),
                            blocking_element_text=top_info.get("text", ""),
                            coordinates=(analysis["center"]["cx"], analysis["center"]["cy"]),
                            details=top_info,
                            confidence=0.95,
                        )

                    # Sticky header / nav bar detection
                    if tag_lower in ("nav", "header") or any(k in cls_lower or k in id_lower for k in ("nav", "header", "topbar", "appbar", "sticky", "navbar")):
                        return DiagnosticReport(
                            reason=FailureReason.OBSCURED_BY_STICKY_HEADER,
                            recommended_remediation=RemediationStrategy.SYNTHETIC_JS_DISPATCH,
                            target_selector=selector_str,
                            blocking_element_tag=top_info.get("tag", ""),
                            blocking_element_text=top_info.get("text", ""),
                            coordinates=(analysis["center"]["cx"], analysis["center"]["cy"]),
                            details=top_info,
                            confidence=0.95,
                        )

                    return DiagnosticReport(
                        reason=FailureReason.OBSCURED_BY_MODAL,
                        recommended_remediation=RemediationStrategy.DISMISS_MODAL,
                        target_selector=selector_str,
                        blocking_element_tag=top_info.get("tag", ""),
                        blocking_element_text=top_info.get("text", ""),
                        coordinates=(analysis["center"]["cx"], analysis["center"]["cy"]),
                        details=top_info,
                        confidence=0.90,
                    )

                if analysis.get("isOffscreen"):
                    return DiagnosticReport(
                        reason=FailureReason.OFFSCREEN_VIEWPORT,
                        recommended_remediation=RemediationStrategy.SCROLL_TO_CENTER,
                        target_selector=selector_str,
                        confidence=0.95,
                    )

            except DOM_PROBE_ERRORS as exc:
                log.debug("TARGET_DOM_ANALYSIS_ERROR selector=%s error=%r", selector_str, exc)

        # Step 3: Parse Playwright exception text clues
        if "intercepts pointer events" in err_msg or "subtree intercepts" in err_msg:
            return DiagnosticReport(
                reason=FailureReason.OBSCURED_BY_BACKDROP,
                recommended_remediation=RemediationStrategy.COORDINATE_CLICK,
                target_selector=selector_str,
                confidence=0.90,
            )

        if "outside of the visible viewport" in err_msg:
            return DiagnosticReport(
                reason=FailureReason.OFFSCREEN_VIEWPORT,
                recommended_remediation=RemediationStrategy.SCROLL_TO_CENTER,
                target_selector=selector_str,
                confidence=0.95,
            )

        if "detached" in err_msg or "context was destroyed" in err_msg:
            return DiagnosticReport(
                reason=FailureReason.DETACHED_OR_VIRTUAL_DOM_MUTATION,
                recommended_remediation=RemediationStrategy.RE_QUERY_AFTER_HYDRATION,
                target_selector=selector_str,
                confidence=0.90,
            )

        # Default fallback
        return DiagnosticReport(
            reason=FailureReason.UNKNOWN,
            recommended_remediation=RemediationStrategy.SYNTHETIC_JS_DISPATCH,
            target_selector=selector_str,
            details={"original_error": str(error)},
            confidence=0.50,
        )

    @classmethod
    def _check_iframes_for_selector(cls, page: Page, selector: str) -> DiagnosticReport | None:
        """Scans page frames to determine if the target resides inside an iframe."""
        try:
            frames = page.frames
            for idx, frame in enumerate(frames):
                if frame == page.main_frame:
                    continue
                try:
                    count = frame.locator(selector).count()
                    if count > 0:
                        return DiagnosticReport(
                            reason=FailureReason.INSIDE_IFRAME,
                            recommended_remediation=RemediationStrategy.PIERCE_IFRAME,
                            target_selector=selector,
                            frame_index=idx,
                            frame_url=frame.url,
                            confidence=0.99,
                        )
                except DOM_PROBE_ERRORS as _exc:
                    log.debug("Skipping frame probe after error: %r", _exc)
                    continue
        except PLAYWRIGHT_LIFECYCLE_ERRORS as _exc:
            log.debug("Ignored outer frame scan error: %r", _exc)
        return None
