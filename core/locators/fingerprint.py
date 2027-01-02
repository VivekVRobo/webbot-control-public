"""
DOM Structural Fingerprint Generator & Matcher
Creates attribute- and structure-weighted signatures for DOM elements
to enable safe, escaped, role-aware element recovery across UI drift, shadow DOM, and iframes.
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass

from playwright.sync_api import Frame, Locator, Page

from core.errors import DOM_PROBE_ERRORS, PLAYWRIGHT_ERRORS

log = logging.getLogger("core.locators.fingerprint")


def _css_attr_value(val: str) -> str:
    """Safely quotes an attribute value for CSS selector strings."""
    return json.dumps(val)


@dataclass
class ElementFingerprint:
    tag: str
    aria_label: str = ""
    role: str = ""
    placeholder: str = ""
    text_snippet: str = ""
    type_attr: str = ""
    data_testid: str = ""
    parent_tag: str = ""
    accessible_name: str = ""
    container: str = ""
    in_shadow_dom: bool = False
    signature_hash: str = ""

    @classmethod
    def capture(cls, locator: Locator) -> ElementFingerprint | None:
        """Captures structural attributes of the located element."""
        try:
            data = locator.evaluate("""el => {
                let container = '';
                if (el.closest) {
                    const modal = el.closest('[role="dialog"], [role="alertdialog"], [aria-modal="true"]');
                    const nav = el.closest('nav, [role="navigation"]');
                    const form = el.closest('form');
                    if (modal) container = 'modal';
                    else if (nav) container = 'navigation';
                    else if (form) container = 'form';
                }
                const root = el.getRootNode && el.getRootNode();
                const inShadow = Boolean(root && root.host);
                return {
                    tag: el.tagName.toLowerCase(),
                    aria_label: el.getAttribute('aria-label') || '',
                    role: el.getAttribute('role') || '',
                    placeholder: el.getAttribute('placeholder') || '',
                    text_snippet: (el.innerText || el.textContent || '').trim().replace(/\\s+/g, ' ').slice(0, 60),
                    type_attr: el.getAttribute('type') || '',
                    data_testid: el.getAttribute('data-testid') || el.getAttribute('data-qa') || '',
                    parent_tag: el.parentElement ? el.parentElement.tagName.toLowerCase() : '',
                    container: container,
                    in_shadow_dom: inShadow,
                };
            }""")
            acc_name = data["aria_label"] or data["placeholder"] or data["text_snippet"]
            sig_raw = (
                f"{data['tag']}:{data['role']}:{data['aria_label']}:"
                f"{data['placeholder']}:{data['type_attr']}:{data['data_testid']}"
            )
            sig_hash = hashlib.sha256(sig_raw.encode("utf-8")).hexdigest()[:12]
            return cls(
                tag=data["tag"],
                aria_label=data["aria_label"],
                role=data["role"],
                placeholder=data["placeholder"],
                text_snippet=data["text_snippet"],
                type_attr=data["type_attr"],
                data_testid=data["data_testid"],
                parent_tag=data["parent_tag"],
                accessible_name=acc_name,
                container=data["container"],
                in_shadow_dom=bool(data["in_shadow_dom"]),
                signature_hash=sig_hash,
            )
        except DOM_PROBE_ERRORS as exc:
            log.debug("FINGERPRINT_CAPTURE_FAILED error=%r", exc)
            return None


class FingerprintMatcher:
    """Weighted, escaped, role- and frame-aware matcher for self-healing element recovery."""

    @classmethod
    def match(cls, page: Page, fp: ElementFingerprint) -> Locator | None:
        roots: list[Page | Frame] = [page]
        try:
            roots.extend(f for f in page.frames if f != page.main_frame)
        except PLAYWRIGHT_ERRORS as _exc:
            log.debug("Ignored frame enumeration error: %r", _exc)

        for root in roots:
            found = cls._match_in_root(root, fp)
            if found is not None:
                return found
        return None

    @classmethod
    def _match_in_root(cls, root: Page | Frame, fp: ElementFingerprint) -> Locator | None:
        # 1. Exact data-testid
        if fp.data_testid:
            cand = root.locator(f'[data-testid={_css_attr_value(fp.data_testid)}]').first
            if cls._exists(cand):
                return cand

        # 2. Playwright semantic role + accessible name
        eff_role = fp.role or cls._implicit_role(fp.tag, fp.type_attr)
        eff_name = fp.aria_label or fp.accessible_name or fp.text_snippet
        if eff_role and eff_name:
            try:
                cand = root.get_by_role(eff_role, name=eff_name, exact=False).first  # type: ignore[arg-type]
                if cls._exists(cand):
                    return cand
            except DOM_PROBE_ERRORS as _exc:
                log.debug("Ignored role fingerprint match error: %r", _exc)

        # 3. Escaped attribute matches
        if fp.aria_label:
            cand = root.locator(f'{fp.tag}[aria-label={_css_attr_value(fp.aria_label)}]').first
            if cls._exists(cand):
                return cand

        if fp.placeholder:
            cand = root.locator(f'{fp.tag}[placeholder={_css_attr_value(fp.placeholder)}]').first
            if cls._exists(cand):
                return cand

        # 4. Escaped text match on interactive tags
        if fp.text_snippet and fp.tag in ("button", "a", "div", "span", "label", "summary"):
            cand = root.locator(f'{fp.tag}:has-text({_css_attr_value(fp.text_snippet)})').first
            if cls._exists(cand):
                return cand

        # 5. Weighted fallback scan across same-tag candidates
        try:
            scored = root.evaluate(
                """(fp) => {
                    const els = Array.from(document.querySelectorAll(fp.tag || '*'));
                    let best = null;
                    let bestScore = 0;
                    for (const el of els) {
                        let s = 0;
                        const aria = el.getAttribute('aria-label') || '';
                        const ph = el.getAttribute('placeholder') || '';
                        const role = el.getAttribute('role') || '';
                        const type = el.getAttribute('type') || '';
                        const txt = (el.innerText || el.textContent || '').trim().replace(/\\s+/g, ' ').slice(0, 60);
                        const ptag = el.parentElement ? el.parentElement.tagName.toLowerCase() : '';
                        if (fp.role && role === fp.role) s += 25;
                        if (fp.type_attr && type === fp.type_attr) s += 15;
                        if (fp.parent_tag && ptag === fp.parent_tag) s += 10;
                        if (fp.aria_label && aria && aria.toLowerCase().includes(fp.aria_label.toLowerCase())) s += 35;
                        if (fp.placeholder && ph && ph.toLowerCase().includes(fp.placeholder.toLowerCase())) s += 30;
                        if (fp.text_snippet && txt && txt.toLowerCase().includes(fp.text_snippet.toLowerCase())) s += 25;
                        if (s > bestScore) {
                            bestScore = s;
                            if (el.id) best = '#' + CSS.escape(el.id);
                            else if (el.getAttribute('data-testid')) best = '[data-testid="' + CSS.escape(el.getAttribute('data-testid')) + '"]';
                            else if (aria) best = el.tagName.toLowerCase() + '[aria-label="' + CSS.escape(aria) + '"]';
                            else best = null;
                        }
                    }
                    return bestScore >= 40 ? best : null;
                }""",
                {
                    "tag": fp.tag,
                    "role": fp.role,
                    "type_attr": fp.type_attr,
                    "parent_tag": fp.parent_tag,
                    "aria_label": fp.aria_label,
                    "placeholder": fp.placeholder,
                    "text_snippet": fp.text_snippet,
                },
            )
            if scored:
                cand = root.locator(scored).first
                if cls._exists(cand):
                    return cand
        except DOM_PROBE_ERRORS as _exc:
            log.debug("Ignored scored fingerprint match error: %r", _exc)

        return None

    @staticmethod
    def _exists(loc: Locator) -> bool:
        try:
            return loc.count() > 0
        except PLAYWRIGHT_ERRORS as _exc:
            log.debug("Ignored locator exists error: %r", _exc)
            return False

    @staticmethod
    def _implicit_role(tag: str, type_attr: str) -> str:
        t = (tag or "").lower()
        it = (type_attr or "").lower()
        if t == "button":
            return "button"
        if t == "a":
            return "link"
        if t == "textarea":
            return "textbox"
        if t == "select":
            return "combobox"
        if t == "input":
            if it == "checkbox":
                return "checkbox"
            if it == "radio":
                return "radio"
            if it == "search":
                return "searchbox"
            if it in ("button", "submit", "reset"):
                return "button"
            return "textbox"
        return ""
