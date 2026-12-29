"""
DATR Durability — Autonomous Self-Healing Remediator
Executes targeted browser-level and DOM-level remediation actions
to eliminate obstacles (modals, cookie banners, scroll locks, backdrops)
and guarantees action execution through synthetic dispatch and CDP coordinate clicks.
"""
from __future__ import annotations

import logging
import time
from typing import Any, ClassVar

from playwright.sync_api import Frame, Locator, Page

from core.durability.diagnostic_reasoner import DiagnosticReport, RemediationStrategy

log = logging.getLogger("core.durability.remediator")


def _is_page_open(page: Any) -> bool:
    if not page:
        return False
    if hasattr(page, "is_closed"):
        try:
            return not page.is_closed()
        except Exception:  # noqa: BLE001
            return False
    return True


class AutonomousRemediator:
    """
    Executes concrete self-healing interventions based on DiagnosticReports.
    Never crashes; always attempts escalating recovery tiers.
    """

    COOKIE_ACCEPT_SELECTORS: ClassVar[list[str]] = [
        "#onetrust-accept-btn-handler",
        "#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll",
        "#accept-recommended-btn-handler",
        'button:has-text("Accept All Cookies")',
        'button:has-text("Allow All Cookies")',
        'button:has-text("Accept all")',
        'button:has-text("Allow all")',
        'button:has-text("Accept All")',
        'button:has-text("Allow All")',
        'button:has-text("I Agree")',
        'button:has-text("I agree")',
        'button:has-text("Accept")',
        'button:has-text("Agree")',
        'button:has-text("Got it")',
        'button:has-text("OK")',
        '[aria-label*="Accept all" i]',
        '[data-testid*="cookie-accept" i]',
    ]

    MODAL_CLOSE_SELECTORS: ClassVar[list[str]] = [
        'button[aria-label="Close" i]',
        'button[aria-label="close" i]',
        'button[aria-label*="dismiss" i]',
        'button.close',
        '.modal-close',
        'button:has-text("Close")',
        'button:has-text("Dismiss")',
        'button:has-text("Cancel")',
        'span:has-text("✕")',
        'span:has-text("×")',
        'button:has-text("×")',
    ]

    UPSELL_AND_DISMISS_SELECTORS: ClassVar[list[str]] = [
        'button:has-text("Stay on free plan")',
        'button:has-text("Keep using free")',
        'button:has-text("Continue with free")',
        'button:has-text("Maybe later")',
        'button:has-text("Not now")',
        'button:has-text("No thanks")',
        'button:has-text("Dismiss")',
        'button:has-text("Got it")',
        'button:has-text("Remind me later")',
        'button:has-text("I understand")',
        'button:has-text("Done")',
        'button:has-text("Next")',
        '[aria-label*="Stay on free" i]',
        '[aria-label*="Dismiss" i]',
        '[aria-label*="Close" i]',
        '[aria-label*="Not now" i]',
        '[data-testid*="dismiss" i]',
        '[data-testid*="close-modal" i]',
    ]

    @classmethod
    def sweep_obstacles(cls, page: Page) -> bool:
        """
        Fast, non-blocking proactive sweeper.
        Eliminates cookie banners, modals, upsell popups, unlocks scroll, and neutralizes backdrops.
        Runs in < 150ms on clean pages.
        """
        if not _is_page_open(page):
            return False

        cleared_any = False

        # Fast in-browser pass first: dismiss fixed backdrop overlays with no interactive content & unlock scroll
        try:
            cleaned = page.evaluate("""() => {
                let count = 0;
                if (document.body && (document.body.style.overflow === 'hidden' || document.body.style.position === 'fixed')) {
                    document.body.style.setProperty('overflow', 'auto', 'important');
                    document.body.style.setProperty('position', 'static', 'important');
                    count++;
                }
                if (document.documentElement && document.documentElement.style.overflow === 'hidden') {
                    document.documentElement.style.setProperty('overflow', 'auto', 'important');
                    count++;
                }
                const overlays = document.querySelectorAll('[class*="backdrop"], [class*="overlay"]:not(main):not(body)');
                overlays.forEach(el => {
                    const st = window.getComputedStyle(el);
                    if ((st.position === 'fixed' || st.position === 'absolute') && !el.innerText.trim()) {
                        el.style.setProperty('pointer-events', 'none', 'important');
                        el.style.setProperty('opacity', '0', 'important');
                        el.style.setProperty('z-index', '-9999', 'important');
                        count++;
                    }
                });
                return count > 0;
            }""")
            if cleaned:
                cleared_any = True
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        # Fast check for upsell / free plan / announcement buttons
        for sel in cls.UPSELL_AND_DISMISS_SELECTORS:
            try:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    log.info("SWEEPING_OBSTACLE selector=%s", sel)
                    loc.click(timeout=800)
                    time.sleep(0.2)
                    cleared_any = True
                    break
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        # Check standard modal close buttons inside dialogs
        for sel in cls.MODAL_CLOSE_SELECTORS:
            try:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    is_in_modal = loc.evaluate("el => Boolean(el.closest('[role=\"dialog\"], [aria-modal=\"true\"], .modal, [class*=\"modal\"], [class*=\"dialog\"]'))", timeout=500)
                    if is_in_modal:
                        log.info("SWEEPING_MODAL_CLOSE selector=%s", sel)
                        loc.click(timeout=800)
                        time.sleep(0.2)
                        cleared_any = True
                        break
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        # Privacy-first overlay / cookie-banner dismissal (never blindly clicks "Accept All Cookies")
        try:
            from core.autonomous.overlays import dismiss_blocking_overlays
            ov = dismiss_blocking_overlays(page)
            if ov.dismissed:
                cleared_any = True
        except Exception as exc:  # noqa: BLE001
            log.debug("PRIVACY_OVERLAY_SWEEP_ERR error=%r", exc)

        return cleared_any

    @classmethod
    def escalated_click(cls, page: Page, target: str | Locator) -> bool:
        """
        Executes a 4-Tier Escalated Click:
        Tier 1: Standard Playwright native click
        Tier 2: Synthetic DOM MouseEvent dispatch (immune to occluding overlays/headers)
        Tier 3: Forced click (bypasses Playwright actionability checks)
        Tier 4: CDP hardware coordinate click
        """
        if not _is_page_open(page):
            return False

        loc = page.locator(target).first if isinstance(target, str) else target

        # Tier 1: Standard Native Click
        try:
            loc.click(timeout=1500)
            return True
        except Exception as exc1:  # noqa: BLE001
            log.debug("TIER_1_CLICK_FAILED error=%r; escalating to Tier 2 (Synthetic JS)", exc1)

        # Tier 2: Synthetic JS Dispatch (dispatches directly to DOM element, immune to occluding overlays/headers)
        try:
            if cls.synthetic_click(page, loc):
                return True
        except Exception as exc2:  # noqa: BLE001
            log.debug("TIER_2_SYNTHETIC_CLICK_FAILED error=%r; escalating to Tier 3 (force=True)", exc2)

        # Tier 3: Forced Click (bypasses actionability checks)
        try:
            loc.click(force=True, timeout=1000)
            return True
        except Exception as exc3:  # noqa: BLE001
            log.debug("TIER_3_FORCE_CLICK_FAILED error=%r; escalating to Tier 4 (CDP coords)", exc3)

        # Tier 4: CDP Coordinate Click
        try:
            return cls.coordinate_click(page, loc)
        except Exception as exc4:  # noqa: BLE001
            log.warning("ALL_4_TIERS_CLICK_FAILED error=%r", exc4)

        return False

    @classmethod
    def remediate(
        cls,
        page: Page,
        report: DiagnosticReport,
        target_selector_or_loc: str | Locator | None = None,
    ) -> bool:
        """
        Executes the prescribed remediation strategy from a DiagnosticReport.
        Returns True if remediation was successfully applied.
        """
        strat = report.recommended_remediation
        log.info("EXECUTING_REMEDIATION strategy=%s reason=%s", strat, report.reason)

        try:
            if strat == RemediationStrategy.DISMISS_COOKIE_BANNER:
                return cls.dismiss_cookie_banners(page)

            elif strat == RemediationStrategy.DISMISS_MODAL:
                return cls.dismiss_modals(page)

            elif strat == RemediationStrategy.NEUTRALIZE_BACKDROP:
                return cls.neutralize_backdrops(page)

            elif strat == RemediationStrategy.UNLOCK_SCROLL:
                return cls.unlock_scroll(page)

            elif strat == RemediationStrategy.SCROLL_TO_CENTER:
                sel = report.target_selector or target_selector_or_loc
                if sel:
                    return cls.scroll_and_center(page, sel)

            elif strat == RemediationStrategy.PIERCE_SHADOW_DOM:
                sel = report.target_selector or target_selector_or_loc
                if sel and isinstance(sel, str):
                    return cls.click_inside_any_shadow_root(page, sel)

            elif strat == RemediationStrategy.PIERCE_IFRAME:
                sel = report.target_selector or target_selector_or_loc
                if sel and isinstance(sel, str):
                    _, loc = cls.pierce_iframes(page, sel)
                    if loc:
                        loc.click(timeout=2500)
                        return True

            elif strat == RemediationStrategy.SYNTHETIC_JS_DISPATCH:
                sel = report.target_selector or target_selector_or_loc
                if sel:
                    return cls.synthetic_click(page, sel)

            elif strat == RemediationStrategy.COORDINATE_CLICK:
                sel = report.target_selector or target_selector_or_loc
                return cls.coordinate_click(page, sel, coords=report.coordinates)

            elif strat == RemediationStrategy.RE_QUERY_AFTER_HYDRATION:
                # Wait for React / Vue hydration to settle
                time.sleep(0.5)
                return True

            elif strat == RemediationStrategy.BACKOFF_AND_WAIT:
                time.sleep(2.0)
                return True

        except Exception as exc:  # noqa: BLE001
            log.warning("REMEDIATION_EXECUTION_ERROR strategy=%s error=%r", strat, exc)

        return False

    @classmethod
    def pierce_shadow_dom_and_click(cls, page: Page, host_selector: str, inner_selector: str) -> bool:
        """Pierces open shadow DOM host and dispatches click on the inner target."""
        if not _is_page_open(page):
            return False
        try:
            return bool(page.evaluate("""([hostSel, innerSel]) => {
                const host = document.querySelector(hostSel);
                if (!host || !host.shadowRoot) return false;
                const inner = host.shadowRoot.querySelector(innerSel);
                if (!inner) return false;
                inner.scrollIntoView({ block: 'center', inline: 'center' });
                inner.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true, view: window }));
                inner.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true, view: window }));
                inner.click();
                return true;
            }""", [host_selector, inner_selector]))
        except Exception as exc:  # noqa: BLE001
            log.warning("PIERCE_SHADOW_DOM_CLICK_FAILED host=%s inner=%s error=%r", host_selector, inner_selector, exc)
            return False

    @classmethod
    def click_inside_any_shadow_root(cls, page: Page, inner_selector: str) -> bool:
        """Finds any open shadow root containing the target selector (supporting arbitrary nesting depth) and clicks it."""
        if not _is_page_open(page):
            return False
        try:
            return bool(page.evaluate("""(sel) => {
                function searchShadow(root) {
                    if (!root) return false;
                    try {
                        const target = root.querySelector(sel);
                        if (target) {
                            target.scrollIntoView({ block: 'center', inline: 'center' });
                            target.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true, view: window }));
                            target.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true, view: window }));
                            target.click();
                            return true;
                        }
                    } catch (_) {}

                    const elements = root.querySelectorAll('*');
                    for (const el of elements) {
                        if (el.shadowRoot) {
                            if (searchShadow(el.shadowRoot)) return true;
                        }
                    }
                    return false;
                }
                return searchShadow(document);
            }""", inner_selector))
        except Exception as exc:  # noqa: BLE001
            log.warning("SHADOW_ROOT_CLICK_FAILED selector=%s error=%r", inner_selector, exc)
            return False

    @classmethod
    def dismiss_cookie_banners(cls, page: Page) -> bool:
        """Finds and clicks cookie consent accept buttons, or removes banner from DOM."""
        if not _is_page_open(page):
            return False

        clicked_any = False
        # Pass 1: Click standard Accept/Agree buttons
        for sel in cls.COOKIE_ACCEPT_SELECTORS:
            try:
                btn = page.locator(sel).first
                if btn.count() > 0 and btn.is_visible():
                    log.info("DISMISSING_COOKIE_BANNER via selector=%s", sel)
                    btn.click(timeout=1200)
                    time.sleep(0.3)
                    clicked_any = True
                    break
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        # Pass 2: Surgical DOM neutralizer to guarantee banner is gone
        try:
            removed = page.evaluate("""() => {
                const selectors = [
                    '#onetrust-banner-sdk',
                    '#onetrust-consent-sdk',
                    '#CybotCookiebotDialog',
                    '#qc-cmp2-container',
                    '[id*="cookie-banner" i]',
                    '[class*="cookie-banner" i]',
                    '[class*="consent-banner" i]',
                    'div[aria-label*="cookie" i]'
                ];
                let count = 0;
                for (const sel of selectors) {
                    const els = document.querySelectorAll(sel);
                    els.forEach(el => {
                        el.style.display = 'none';
                        el.remove();
                        count++;
                    });
                }
                return count > 0;
            }""")
            if removed or clicked_any:
                log.info("COOKIE_BANNER_DISMISSED_SUCCESSFULLY")
                return True
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        return clicked_any

    @classmethod
    def dismiss_modals(cls, page: Page) -> bool:
        """Dismisses active modal dialogs by clicking close buttons or pressing Escape."""
        if not _is_page_open(page):
            return False

        # Pass 1: Click explicit close buttons within active modal
        for sel in cls.MODAL_CLOSE_SELECTORS:
            try:
                btn = page.locator(sel).first
                if btn.count() > 0 and btn.is_visible():
                    log.info("DISMISSING_MODAL via close button=%s", sel)
                    btn.click(timeout=1200)
                    time.sleep(0.3)
                    return True
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        # Pass 2: Dispatch Escape key
        try:
            page.keyboard.press("Escape")
            time.sleep(0.3)
            return True
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        return False

    @classmethod
    def neutralize_backdrops(cls, page: Page) -> bool:
        """
        Disables pointer-events and opacity on floating backdrop overlays
        preventing underlying interaction without destroying page layout.
        """
        if not _is_page_open(page):
            return False

        try:
            neutralized = page.evaluate("""() => {
                const backdrops = document.querySelectorAll(
                    '.modal-backdrop, [class*="backdrop"], [class*="overlay"]:not(main):not(body)'
                );
                let count = 0;
                backdrops.forEach(el => {
                    const pos = window.getComputedStyle(el).position;
                    if (pos === 'fixed' || pos === 'absolute') {
                        el.style.setProperty('pointer-events', 'none', 'important');
                        el.style.setProperty('opacity', '0', 'important');
                        el.style.setProperty('z-index', '-9999', 'important');
                        count++;
                    }
                });
                return count > 0;
            }""")
            if neutralized:
                log.info("NEUTRALIZED_OVERLAY_BACKDROPS")
                return True
        except Exception as exc:  # noqa: BLE001
            log.debug("BACKDROP_NEUTRALIZATION_FAILED error=%r", exc)

        return False

    @classmethod
    def unlock_scroll(cls, page: Page) -> bool:
        """Removes overflow lockouts on body and html elements."""
        if not _is_page_open(page):
            return False

        try:
            page.evaluate("""() => {
                document.body.style.setProperty('overflow', 'auto', 'important');
                document.documentElement.style.setProperty('overflow', 'auto', 'important');
                document.body.style.setProperty('position', 'static', 'important');
            }""")
            return True
        except Exception:  # noqa: BLE001
            return False

    @classmethod
    def scroll_and_center(cls, page: Page, target: str | Locator) -> bool:
        """Smoothly scrolls element to exact center of viewport."""
        if not _is_page_open(page):
            return False

        try:
            if isinstance(target, str):
                page.evaluate("""(sel) => {
                    const el = document.querySelector(sel);
                    if (el) el.scrollIntoView({behavior: 'instant', block: 'center', inline: 'center'});
                }""", target)
            else:
                target.evaluate("el => el.scrollIntoView({behavior: 'instant', block: 'center', inline: 'center'})")
            time.sleep(0.2)
            return True
        except Exception as exc:  # noqa: BLE001
            log.debug("SCROLL_AND_CENTER_FAILED error=%r", exc)
            return False

    @classmethod
    def pierce_iframes(cls, page: Page, selector: str) -> tuple[Frame | None, Locator | None]:
        """Scans all frames on page to locate element nested in an iframe."""
        if not _is_page_open(page):
            return None, None

        for frame in page.frames:
            if frame == page.main_frame:
                continue
            try:
                loc = frame.locator(selector).first
                if loc.count() > 0:
                    return frame, loc
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        return None, None

    @classmethod
    def synthetic_click(cls, page: Page, target: str | Locator) -> bool:
        """
        Dispatches native JavaScript MouseEvent sequence directly on DOM element.
        Bypasses Playwright actionability checks, hit-box interception, and transparent overlays.
        """
        if not _is_page_open(page):
            return False

        try:
            if isinstance(target, str):
                return page.evaluate("""(sel) => {
                    const el = document.querySelector(sel);
                    if (!el) return false;
                    const opts = { bubbles: true, cancelable: true, view: window };
                    el.dispatchEvent(new MouseEvent('mousedown', opts));
                    el.dispatchEvent(new MouseEvent('mouseup', opts));
                    el.dispatchEvent(new MouseEvent('click', opts));
                    if (typeof el.click === 'function') el.click();
                    return true;
                }""", target)
            else:
                return target.evaluate("""el => {
                    const opts = { bubbles: true, cancelable: true, view: window };
                    el.dispatchEvent(new MouseEvent('mousedown', opts));
                    el.dispatchEvent(new MouseEvent('mouseup', opts));
                    el.dispatchEvent(new MouseEvent('click', opts));
                    if (typeof el.click === 'function') el.click();
                    return true;
                }""")
        except Exception as exc:  # noqa: BLE001
            log.debug("SYNTHETIC_CLICK_FAILED error=%r", exc)
            return False

    @classmethod
    def synthetic_type(cls, page: Page, target: str | Locator, text: str) -> bool:
        """
        Dispatches native input events directly into element,
        properly updating React / Vue / Angular internal value trackers.
        """
        if not _is_page_open(page):
            return False

        try:
            script = """({ target, val }) => {
                let el = (typeof target === 'string') ? document.querySelector(target) : target;
                if (!el) return false;
                el.focus();

                if (el.isContentEditable || el.getAttribute('contenteditable') === 'true') {
                    const ok = document.execCommand('insertText', false, val);
                    if (!ok || el.innerText !== val) {
                        el.innerText = val;
                    }
                    el.dispatchEvent(new InputEvent('input', { bubbles: true, cancelable: true, inputType: 'insertText', data: val }));
                    el.dispatchEvent(new Event('change', { bubbles: true }));
                    return true;
                }

                // Call prototype setter to notify React's internal value tracker
                const proto = el instanceof HTMLTextAreaElement
                    ? window.HTMLTextAreaElement.prototype
                    : window.HTMLInputElement.prototype;
                const descriptor = Object.getOwnPropertyDescriptor(proto, 'value');

                if (descriptor && descriptor.set) {
                    descriptor.set.call(el, val);
                } else {
                    el.value = val;
                }

                el.dispatchEvent(new Event('input', { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
                return true;
            }"""

            if isinstance(target, str):
                return page.evaluate(script, {"target": target, "val": text})
            else:
                return target.evaluate(
                    """(el, val) => {
                        el.focus();
                        if (el.isContentEditable || el.getAttribute('contenteditable') === 'true') {
                            const ok = document.execCommand('insertText', false, val);
                            if (!ok || el.innerText !== val) {
                                el.innerText = val;
                            }
                            el.dispatchEvent(new InputEvent('input', { bubbles: true, cancelable: true, inputType: 'insertText', data: val }));
                            el.dispatchEvent(new Event('change', { bubbles: true }));
                            return true;
                        }
                        const proto = el instanceof HTMLTextAreaElement
                            ? window.HTMLTextAreaElement.prototype
                            : window.HTMLInputElement.prototype;
                        const descriptor = Object.getOwnPropertyDescriptor(proto, 'value');
                        if (descriptor && descriptor.set) {
                            descriptor.set.call(el, val);
                        } else {
                            el.value = val;
                        }
                        el.dispatchEvent(new Event('input', { bubbles: true }));
                        el.dispatchEvent(new Event('change', { bubbles: true }));
                        return true;
                    }""",
                    text,
                )
        except Exception as exc:  # noqa: BLE001
            log.debug("SYNTHETIC_TYPE_FAILED error=%r", exc)
            return False

    @classmethod
    def coordinate_click(
        cls,
        page: Page,
        target: str | Locator | None,
        coords: tuple[float, float] | None = None,
    ) -> bool:
        """
        Calculates viewport center coordinates and dispatches CDP hardware mouse click.
        Works even if element has custom pseudo-elements or hit-box wrapping.
        """
        if not _is_page_open(page):
            return False

        target_x: float = 0.0
        target_y: float = 0.0

        if coords and len(coords) == 2:
            target_x, target_y = coords
        elif target is not None:
            try:
                if isinstance(target, str):
                    box = page.evaluate("""(sel) => {
                        const el = document.querySelector(sel);
                        if (!el) return null;
                        const r = el.getBoundingClientRect();
                        return { x: r.left, y: r.top, width: r.width, height: r.height };
                    }""", target)
                else:
                    box = target.bounding_box(timeout=800)

                if box:
                    target_x = box["x"] + box["width"] / 2
                    target_y = box["y"] + box["height"] / 2
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)

        if target_x > 0 and target_y > 0:
            try:
                log.info("DISPATCHING_CDP_COORDINATE_CLICK at (%.1f, %.1f)", target_x, target_y)
                page.mouse.click(target_x, target_y)
                time.sleep(0.2)
                return True
            except Exception as exc:  # noqa: BLE001
                log.debug("COORDINATE_CLICK_FAILED error=%r", exc)

        return False
