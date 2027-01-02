"""Post-action effect verification (prevents silent false-successes across arbitrary web apps)."""
from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass, field
from typing import Any, cast

from playwright.sync_api import Locator, Page

from core.errors import DOM_PROBE_ERRORS, PLAYWRIGHT_ERRORS, PLAYWRIGHT_LIFECYCLE_ERRORS

log = logging.getLogger("core.autonomous.verifier")


@dataclass
class ActionBaseline:
    """Pre-action page & target element snapshot captured right before dispatching an action."""
    url: str = ""
    title: str = ""
    dom_signature: str = ""
    element_value: str | None = None
    element_checked: bool | None = None
    element_expanded: str | None = None
    element_pressed: str | None = None
    active_dialogs: int = 0
    error_texts: list[str] = field(default_factory=list)
    network_responses: list[tuple[int, str]] = field(default_factory=list)
    listener_cleanup: Any = None


@dataclass
class VerificationResult:
    """Result of concrete post-action effect verification."""
    verified: bool
    signals: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    url_changed: bool = False
    dom_changed: bool = False
    failed_requests: list[str] = field(default_factory=list)


def _dom_snapshot(page: Page) -> dict[str, Any]:
    try:
        return cast(dict[str, Any], page.evaluate("""() => {
            const body = document.body;
            const count = body ? body.getElementsByTagName('*').length : 0;
            const text = body ? (body.innerText || '').slice(0, 6000) : '';
            const dialogs = document.querySelectorAll('[role="dialog"]:not([aria-hidden="true"]), [role="alertdialog"]:not([aria-hidden="true"]), [aria-modal="true"]').length;
            const alerts = Array.from(document.querySelectorAll('main [role="alert"]:not(:empty), [role="alert"][class*="error"], [role="alert"][class*="toast"], .error-message:not(:empty)'))
                .map(n => (n.innerText || '').trim().slice(0, 200))
                .filter(Boolean)
                .slice(0, 5);
            return { count, text, dialogs, alerts };
        }"""))
    except DOM_PROBE_ERRORS as exc:
        log.debug("DOM snapshot probe failed: %r", exc)
        return {"count": 0, "text": "", "dialogs": 0, "alerts": []}


def _hash_dom(snap: dict[str, Any]) -> str:
    raw = f"{snap.get('count', 0)}:{snap.get('dialogs', 0)}:{snap.get('text', '')}"
    return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()[:16]


def _read_element_state(locator: Locator | None, timeout_ms: int = 400) -> dict[str, Any]:
    if locator is None:
        return {}
    try:
        if hasattr(locator, "count") and locator.count() == 0:
            return {}
        return cast(dict[str, Any], locator.evaluate("""el => {
            const tag = el.tagName.toLowerCase();
            let val = null;
            let selectedLabel = '';
            if (tag === 'input' || tag === 'textarea' || tag === 'select') val = String(el.value ?? '');
            else if (el.getAttribute('contenteditable') === 'true' || el.isContentEditable) val = (el.innerText || '').trim();
            if (tag === 'select' && el.selectedOptions) {
                selectedLabel = Array.from(el.selectedOptions).map(o => (o.textContent || o.label || '').trim()).join(' ');
            }
            let checked = null;
            if (tag === 'input' && ['checkbox', 'radio'].includes((el.type || '').toLowerCase())) checked = Boolean(el.checked);
            else if (el.hasAttribute('aria-checked')) checked = el.getAttribute('aria-checked') === 'true';
            return {
                value: val,
                selected_label: selectedLabel,
                checked: checked,
                expanded: el.getAttribute('aria-expanded'),
                pressed: el.getAttribute('aria-pressed'),
            };
        }""", timeout=timeout_ms))
    except DOM_PROBE_ERRORS as exc:
        log.debug("Element state probe failed: %r", exc)
        return {}


class EffectVerifier:
    """Verifies that browser actions actually produced an observable, non-error state change."""

    @classmethod
    def capture_baseline(cls, page: Page, locator: Locator | None = None) -> ActionBaseline:
        snap = _dom_snapshot(page)
        el_state = _read_element_state(locator)
        responses: list[tuple[int, str]] = []

        def _on_response(resp: Any) -> None:
            try:
                rtype = getattr(getattr(resp, "request", None), "resource_type", "")
                if rtype in ("xhr", "fetch", "document"):
                    status = getattr(resp, "status", None)
                    if status is None:
                        return
                    responses.append((int(status), str(getattr(resp, "url", ""))[:180]))
            except DOM_PROBE_ERRORS as _exc:
                log.debug("Ignored response listener error: %r", _exc)

        cleanup = None
        try:
            page.on("response", _on_response)
            cleanup = lambda: page.remove_listener("response", _on_response)
        except PLAYWRIGHT_LIFECYCLE_ERRORS as _exc:
            log.debug("Ignored listener attach error: %r", _exc)

        title = ""
        try:
            title = page.title()
        except PLAYWRIGHT_ERRORS as _exc:
            log.debug("Ignored page.title() error: %r", _exc)

        return ActionBaseline(
            url=page.url if hasattr(page, "url") else "",
            title=title,
            dom_signature=_hash_dom(snap),
            element_value=el_state.get("value"),
            element_checked=el_state.get("checked"),
            element_expanded=el_state.get("expanded"),
            element_pressed=el_state.get("pressed"),
            active_dialogs=int(snap.get("dialogs", 0)),
            error_texts=list(snap.get("alerts", [])),
            network_responses=responses,
            listener_cleanup=cleanup,
        )

    @classmethod
    def verify(
        cls,
        page: Page,
        action: str,
        baseline: ActionBaseline,
        *,
        expected_value: str = "",
        locator: Locator | None = None,
        timeout_ms: int = 2000,
    ) -> VerificationResult:
        signals: list[str] = []
        errors: list[str] = []
        deadline = time.monotonic() + (timeout_ms / 1000.0)
        url_changed = False
        dom_changed = False

        try:
            while True:
                cur_url = page.url if hasattr(page, "url") else ""
                snap = _dom_snapshot(page)
                cur_sig = _hash_dom(snap)
                cur_state = _read_element_state(locator)

                url_changed = cur_url != baseline.url
                dom_changed = cur_sig != baseline.dom_signature
                new_alerts = [a for a in snap.get("alerts", []) if a not in baseline.error_texts]
                failed_reqs = []
                for s, u in baseline.network_responses:
                    if s < 400:
                        continue
                    ul = u.lower()
                    # Ignore benign Fastly/browser background 401 PAT probes & decorative logo/favicon 404s
                    if s == 401 and any(tok in ul for tok in ("/_fs-ch-", "/pat?", "/.well-known/")):
                        continue
                    if s == 404 and any(tok in ul for tok in ("/logo", "favicon", ".svg", ".png", ".jpg", ".webp", ".ico", ".woff")):
                        continue
                    from core.security.redactor import redact_text
                    failed_reqs.append(f"{s} {redact_text(u)}")
                ok_reqs = [f"{s} {u}" for s, u in baseline.network_responses if 200 <= s < 300]

                if new_alerts:
                    errors.append(f"New alert/error banner: {new_alerts[0]}")
                if failed_reqs:
                    errors.append(f"Failed network request(s): {failed_reqs[0]}")

                if action in ("type", "fill"):
                    actual_val = cur_state.get("value")
                    if actual_val is not None:
                        if expected_value in actual_val:
                            signals.append("value_persisted")
                            return VerificationResult(
                                verified=not bool(errors),
                                signals=signals,
                                errors=errors,
                                url_changed=url_changed,
                                dom_changed=dom_changed,
                                failed_requests=failed_reqs,
                            )
                    elif dom_changed:
                        signals.append("dom_changed_after_type")
                        break

                elif action in ("toggle", "check"):
                    if cur_state.get("checked") is not None and cur_state.get("checked") != baseline.element_checked:
                        signals.append("checked_state_changed")
                        break
                    if cur_state.get("pressed") is not None and cur_state.get("pressed") != baseline.element_pressed:
                        signals.append("pressed_state_changed")
                        break

                elif action == "select":
                    actual_val = cur_state.get("value")
                    sel_label = str(cur_state.get("selected_label") or "")
                    exp_low = expected_value.lower()
                    if (actual_val is not None and (actual_val == expected_value or exp_low in actual_val.lower())) or (
                        sel_label and (sel_label.lower() == exp_low or exp_low in sel_label.lower())
                    ):
                        signals.append("selected_value_persisted")
                        break

                elif action == "search":
                    if url_changed:
                        signals.append("url_changed")
                    if dom_changed:
                        signals.append("dom_changed")
                    if ok_reqs:
                        signals.append("xhr_2xx")
                    if signals:
                        break

                else:  # click or generic interaction
                    if url_changed:
                        signals.append("url_changed")
                    if dom_changed:
                        signals.append("dom_changed")
                    if int(snap.get("dialogs", 0)) != baseline.active_dialogs:
                        signals.append("dialog_state_changed")
                    if cur_state.get("expanded") != baseline.element_expanded:
                        signals.append("expanded_state_changed")
                    if cur_state.get("pressed") != baseline.element_pressed:
                        signals.append("pressed_state_changed")
                    if cur_state.get("checked") != baseline.element_checked:
                        signals.append("checked_state_changed")
                    if ok_reqs:
                        signals.append("xhr_2xx")
                    if signals:
                        break

                if time.monotonic() >= deadline:
                    break
                time.sleep(0.15)

            # Final failure classification if no observable effect occurred
            from core.security.redactor import redact_text
            failed_reqs = [
                f"{s} {redact_text(u)}"
                for s, u in baseline.network_responses
                if s >= 400
                and not (s == 401 and any(tok in u.lower() for tok in ("/_fs-ch-", "/pat?", "/.well-known/")))
                and not (s == 404 and any(tok in u.lower() for tok in ("/logo", "favicon", ".svg", ".png", ".jpg", ".webp", ".ico", ".woff")))
            ]
            if action in ("type", "fill") and "value_persisted" not in signals:
                errors.append(f"Typed value did not persist (expected substring={expected_value!r})")
            elif action == "select" and "selected_value_persisted" not in signals:
                errors.append(f"Selected value did not persist (expected={expected_value!r})")
            elif not signals and not errors:
                errors.append(f"No observable page or element change after '{action}'")

            return VerificationResult(
                verified=bool(signals) and not bool(errors),
                signals=signals,
                errors=errors,
                url_changed=url_changed,
                dom_changed=dom_changed,
                failed_requests=failed_reqs,
            )
        finally:
            if baseline.listener_cleanup:
                try:
                    baseline.listener_cleanup()
                except PLAYWRIGHT_LIFECYCLE_ERRORS as _exc:
                    log.debug("Ignored listener cleanup error: %r", _exc)
