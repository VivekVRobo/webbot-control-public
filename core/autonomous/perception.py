"""Unified multi-modal page perception: ARIA snapshot + shadow DOM + iframe + unique selector validation."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from playwright.sync_api import Frame, Locator, Page

from core.errors import DOM_PROBE_ERRORS, PLAYWRIGHT_IO_ERRORS

log = logging.getLogger("core.autonomous.perception")


@dataclass
class PerceivedElement:
    """Normalized representation of an interactive element across main DOM, shadow roots, and iframes."""
    ref: str
    index: int
    tag: str
    role: str
    name: str
    selector: str
    placeholder: str = ""
    value: str = ""
    element_type: str = ""
    container: str = "main"
    frame_path: list[str] = field(default_factory=list)
    in_shadow_dom: bool = False
    is_unique_selector: bool = False
    aria_states: dict[str, Any] = field(default_factory=dict)
    bounding_box: dict[str, float] = field(default_factory=dict)
    is_visible: bool = True
    is_enabled: bool = True
    attributes: dict[str, str] = field(default_factory=dict)


@dataclass
class PageSnapshot:
    """Point-in-time semantic snapshot of a page for deterministic and AI-assisted resolution."""
    url: str
    domain: str
    title: str
    elements: list[PerceivedElement] = field(default_factory=list)
    aria_snapshot: str = ""
    screenshot: bytes | None = None
    password_boxes: list[dict[str, float]] = field(default_factory=list)
    active_dialogs: int = 0
    error_banners: list[str] = field(default_factory=list)
    site_profile: dict[str, Any] | None = None
    lang: str = ""
    is_rtl: bool = False

    def by_ref(self, ref: str) -> PerceivedElement | None:
        for el in self.elements:
            if el.ref == ref:
                return el
        return None


_HARVEST_JS = """(maxElements) => {
    const interactiveTags = new Set(['button', 'a', 'input', 'textarea', 'select', 'details', 'summary']);
    const interactiveRoles = new Set([
        'button', 'link', 'textbox', 'searchbox', 'combobox',
        'checkbox', 'radio', 'tab', 'menuitem', 'switch', 'option', 'listbox'
    ]);
    const results = [];
    const seen = new Set();

    function isVisible(el) {
        if (!el || el.nodeType !== 1) return false;
        const style = window.getComputedStyle(el);
        if (style.display === 'none' || style.visibility === 'hidden' || parseFloat(style.opacity || '1') === 0) {
            return false;
        }
        const rect = el.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0 && rect.bottom > 0 && rect.right > 0;
    }

    function implicitRole(el) {
        const tag = el.tagName.toLowerCase();
        if (tag === 'button') return 'button';
        if (tag === 'a' && el.hasAttribute('href')) return 'link';
        if (tag === 'textarea') return 'textbox';
        if (tag === 'select') return 'combobox';
        if (tag === 'summary') return 'button';
        if (tag === 'input') {
            const t = (el.getAttribute('type') || 'text').toLowerCase();
            if (t === 'checkbox') return 'checkbox';
            if (t === 'radio') return 'radio';
            if (t === 'search') return 'searchbox';
            if (['button', 'submit', 'reset'].includes(t)) return 'button';
            if (['file'].includes(t)) return 'file';
            return 'textbox';
        }
        if (el.getAttribute('contenteditable') === 'true' || el.isContentEditable) return 'textbox';
        return '';
    }

    function accessibleName(el, root) {
        const ariaLabel = (el.getAttribute('aria-label') || '').trim();
        if (ariaLabel) return ariaLabel.slice(0, 120);

        const labelledBy = el.getAttribute('aria-labelledby');
        if (labelledBy) {
            const parts = labelledBy.split(/\\s+/).map(id => {
                const n = (root && root.getElementById) ? root.getElementById(id) : document.getElementById(id);
                return n ? (n.innerText || n.textContent || '').trim() : '';
            }).filter(Boolean);
            if (parts.length) return parts.join(' ').slice(0, 120);
        }

        if (el.id) {
            const lbl = (root || document).querySelector(`label[for="${CSS.escape(el.id)}"]`)
                || document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
            if (lbl) {
                const t = (lbl.innerText || lbl.textContent || '').trim();
                if (t) return t.slice(0, 120);
            }
        }

        const parentLabel = el.closest && el.closest('label');
        if (parentLabel) {
            const t = (parentLabel.innerText || parentLabel.textContent || '').trim().replace(/\\s+/g, ' ');
            if (t) return t.slice(0, 120);
        }

        const ph = (el.getAttribute('placeholder') || '').trim();
        const title = (el.getAttribute('title') || '').trim();
        const alt = (el.getAttribute('alt') || '').trim();
        const text = (el.innerText || el.textContent || '').trim().replace(/\\s+/g, ' ');
        return (text || ph || title || alt || el.getAttribute('name') || el.getAttribute('data-testid') || '').slice(0, 120);
    }

    function isUnique(sel, root) {
        try {
            return (root || document).querySelectorAll(sel).length === 1;
        } catch (e) {
            return false;
        }
    }

    function buildSelector(el, root, inShadow) {
        const tag = el.tagName.toLowerCase();
        const candidates = [];
        if (el.id) candidates.push(`#${CSS.escape(el.id)}`);
        const testId = el.getAttribute('data-testid') || el.getAttribute('data-qa') || el.getAttribute('data-test');
        if (testId) candidates.push(`[data-testid="${CSS.escape(testId)}"]`);
        const ariaLabel = el.getAttribute('aria-label');
        if (ariaLabel && ariaLabel.length < 80) candidates.push(`${tag}[aria-label="${CSS.escape(ariaLabel)}"]`);
        const name = el.getAttribute('name');
        if (name) candidates.push(`${tag}[name="${CSS.escape(name)}"]`);
        const placeholder = el.getAttribute('placeholder');
        if (placeholder && placeholder.length < 80) candidates.push(`${tag}[placeholder="${CSS.escape(placeholder)}"]`);
        if (tag === 'a' && el.getAttribute('href')) {
            const href = el.getAttribute('href');
            if (href && href.length < 80 && !href.startsWith('javascript:')) {
                candidates.push(`a[href="${CSS.escape(href)}"]`);
            }
        }
        for (const c of candidates) {
            if (isUnique(c, root)) {
                return { selector: c, unique: true };
            }
        }
        // Build short anchored CSS path using :nth-of-type
        const parts = [];
        let cur = el;
        let depth = 0;
        while (cur && cur.nodeType === 1 && depth < 5) {
            let part = cur.tagName.toLowerCase();
            if (cur.id) {
                parts.unshift(`#${CSS.escape(cur.id)}`);
                break;
            }
            const parent = cur.parentElement;
            if (parent) {
                const sibs = Array.from(parent.children).filter(s => s.tagName === cur.tagName);
                if (sibs.length > 1) {
                    const idx = sibs.indexOf(cur) + 1;
                    part += `:nth-of-type(${idx})`;
                }
            }
            parts.unshift(part);
            cur = parent;
            depth++;
        }
        const pathSel = parts.join(' > ');
        return { selector: pathSel || tag, unique: !inShadow && isUnique(pathSel, root) };
    }

    function containerLabel(el) {
        if (!el.closest) return 'main';
        const modal = el.closest('[role="dialog"], [role="alertdialog"], [aria-modal="true"]');
        if (modal) {
            const h = modal.querySelector('h1,h2,h3,h4,[role="heading"]');
            return h ? `modal:${(h.innerText || '').trim().slice(0, 40)}` : 'modal';
        }
        const row = el.closest('tr');
        if (row) {
            const rt = (row.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 60);
            if (rt) return `row:${rt}`;
        }
        const nav = el.closest('nav, [role="navigation"]');
        if (nav) return 'navigation';
        const header = el.closest('header, [role="banner"]');
        if (header) return 'header';
        const form = el.closest('form');
        if (form) {
            const label = form.getAttribute('aria-label') || form.getAttribute('name') || form.id || '';
            return label ? `form:${label.slice(0, 40)}` : 'form';
        }
        return 'main';
    }

    function collect(root, inShadow) {
        if (results.length >= maxElements) return;
        const nodes = root.querySelectorAll('*');
        for (const el of nodes) {
            if (results.length >= maxElements) break;
            if (el.shadowRoot) {
                collect(el.shadowRoot, true);
            }
            if (seen.has(el)) continue;
            const tag = el.tagName.toLowerCase();
            if (['script', 'style', 'noscript', 'meta', 'link', 'svg', 'path'].includes(tag)) continue;

            const explicitRole = (el.getAttribute('role') || '').toLowerCase();
            const role = explicitRole || implicitRole(el);
            const isCe = el.getAttribute('contenteditable') === 'true' || el.isContentEditable;
            const tabIdx = el.getAttribute('tabindex');
            const isInteractive = interactiveTags.has(tag)
                || interactiveRoles.has(role)
                || isCe
                || el.hasAttribute('onclick')
                || (tabIdx !== null && tabIdx !== '-1');
            if (!isInteractive) continue;
            if (tag === 'input' && (el.getAttribute('type') || '').toLowerCase() === 'hidden') continue;
            if (!isVisible(el)) continue;

            seen.add(el);
            const rect = el.getBoundingClientRect();
            const selInfo = buildSelector(el, root, inShadow);
            const states = {};
            if (el.disabled || el.getAttribute('aria-disabled') === 'true') states.disabled = true;
            if (typeof el.checked === 'boolean' && ['checkbox', 'radio'].includes((el.type || '').toLowerCase())) {
                states.checked = el.checked;
            }
            for (const attr of ['aria-checked', 'aria-expanded', 'aria-selected', 'aria-pressed', 'aria-required']) {
                const v = el.getAttribute(attr);
                if (v !== null) states[attr.replace('aria-', '')] = v;
            }
            const value = (el.tagName.toLowerCase() === 'select' || el.tagName.toLowerCase() === 'input' || el.tagName.toLowerCase() === 'textarea')
                ? String(el.value || '')
                : (isCe ? (el.innerText || '').slice(0, 200) : '');

            results.push({
                tag: tag,
                role: role || tag,
                name: accessibleName(el, root),
                selector: selInfo.selector,
                is_unique_selector: selInfo.unique,
                in_shadow_dom: inShadow,
                placeholder: el.getAttribute('placeholder') || '',
                value: (el.type === 'password') ? '' : value,
                element_type: el.getAttribute('type') || '',
                container: containerLabel(el),
                aria_states: states,
                bounding_box: {
                    x: Math.round(rect.x),
                    y: Math.round(rect.y),
                    width: Math.round(rect.width),
                    height: Math.round(rect.height),
                },
                is_visible: true,
                is_enabled: !(el.disabled || el.getAttribute('aria-disabled') === 'true'),
                attributes: {
                    id: el.id || '',
                    name: el.getAttribute('name') || '',
                    'data-testid': el.getAttribute('data-testid') || '',
                    'aria-label': el.getAttribute('aria-label') || '',
                    href: tag === 'a' ? (el.getAttribute('href') || '').slice(0, 120) : '',
                },
            });
        }
    }

    collect(document, false);
    const activeDialogs = document.querySelectorAll('[role="dialog"]:not([aria-hidden="true"]), [role="alertdialog"]:not([aria-hidden="true"]), [aria-modal="true"]').length;
    const errorBanners = Array.from(document.querySelectorAll('main [role="alert"]:not(:empty), [role="alert"][class*="error"], [role="alert"][class*="toast"]'))
        .map(n => (n.innerText || '').trim().slice(0, 240))
        .filter(Boolean)
        .slice(0, 5);
    return { elements: results, activeDialogs, errorBanners };
}"""


class PagePerceiver:
    """Builds unified PageSnapshots across main frame, open shadow roots, and child frames."""

    @classmethod
    def capture(
        cls,
        page: Page,
        *,
        include_aria_snapshot: bool = True,
        include_frames: bool = True,
        include_screenshot: bool = False,
        include_site_profile: bool = True,
        max_elements: int = 200,
    ) -> PageSnapshot:
        url = ""
        title = ""
        try:
            url = page.url
        except DOM_PROBE_ERRORS as _exc:
            log.debug("Ignored error: %r", _exc)
        try:
            title = page.title()
        except DOM_PROBE_ERRORS as _exc:
            log.debug("Ignored error: %r", _exc)
        domain = urlparse(url).netloc.lower()

        elements: list[PerceivedElement] = []
        active_dialogs = 0
        error_banners: list[str] = []

        # 1. Main frame + open shadow DOM (retry briefly if client-side redirect destroys execution context)
        import time as _time
        for attempt in range(3):
            try:
                main_res = page.evaluate(_HARVEST_JS, max_elements)
                active_dialogs = int(main_res.get("activeDialogs", 0))
                error_banners = list(main_res.get("errorBanners", []))
                elements = []
                for item in main_res.get("elements", []):
                    idx = len(elements) + 1
                    elements.append(cls._to_perceived(item, idx, frame_path=[]))
                # Retry briefly when a live HTTP(S) page returns a blank splash/hydration shell (0 elements & empty title)
                if (
                    not elements
                    and not title
                    and url.startswith(("http://", "https://"))
                    and attempt < 2
                ):
                    _time.sleep(1.0)
                    try:
                        page.wait_for_load_state("domcontentloaded", timeout=3500)
                    except DOM_PROBE_ERRORS as _exc:
                        log.debug("Ignored error: %r", _exc)
                    try:
                        url = page.url
                        domain = urlparse(url).netloc.lower()
                        title = page.title()
                    except DOM_PROBE_ERRORS as _exc:
                        log.debug("Ignored error: %r", _exc)
                    continue
                break
            except DOM_PROBE_ERRORS as exc:
                msg = str(exc).lower()
                if attempt < 2 and ("execution context" in msg or "navigation" in msg or "target closed" not in msg):
                    log.debug("PERCEPTION_RETRY attempt=%d url=%s error=%r", attempt + 1, url, exc)
                    try:
                        page.wait_for_load_state("domcontentloaded", timeout=3500)
                    except DOM_PROBE_ERRORS as _exc:
                        log.debug("Ignored error: %r", _exc)
                    _time.sleep(0.75)
                    try:
                        url = page.url
                        domain = urlparse(url).netloc.lower()
                        title = page.title()
                    except DOM_PROBE_ERRORS as _exc:
                        log.debug("Ignored error: %r", _exc)
                    continue
                log.warning("PERCEPTION_MAIN_FAILED url=%s error=%r", url, exc)
                break

        # 2. Child frames (if enabled and capacity remains)
        if include_frames and len(elements) < max_elements:
            try:
                for fi, frame in enumerate(page.frames):
                    if frame == page.main_frame:
                        continue
                    remaining = max_elements - len(elements)
                    if remaining <= 0:
                        break
                    frame_hint = frame.name or frame.url or f"frame[{fi}]"
                    try:
                        f_res = frame.evaluate(_HARVEST_JS, remaining)
                        for item in f_res.get("elements", []):
                            idx = len(elements) + 1
                            elements.append(cls._to_perceived(item, idx, frame_path=[frame_hint]))
                    except DOM_PROBE_ERRORS as _exc:
                        log.debug("Skipping item after error: %r", _exc)
                        continue
            except DOM_PROBE_ERRORS as exc:
                log.debug("PERCEPTION_FRAMES_FAILED error=%r", exc)

        # 3. Playwright 1.58 native ARIA snapshot
        aria_yaml = ""
        if include_aria_snapshot:
            try:
                aria_yaml = page.locator("body").aria_snapshot(timeout=2500)
            except DOM_PROBE_ERRORS as exc:
                log.debug("ARIA_SNAPSHOT_FAILED error=%r", exc)

        # 4. Optional viewport screenshot for visual grounding
        screenshot_bytes: bytes | None = None
        if include_screenshot:
            try:
                screenshot_bytes = page.screenshot(full_page=False, timeout=4000)
            except PLAYWRIGHT_IO_ERRORS as exc:
                log.debug("PERCEPTION_SCREENSHOT_FAILED error=%r", exc)

        snap = PageSnapshot(
            url=url,
            domain=domain,
            title=title,
            elements=elements,
            aria_snapshot=aria_yaml,
            screenshot=screenshot_bytes,
            active_dialogs=active_dialogs,
            error_banners=error_banners,
        )
        if include_site_profile:
            try:
                from core.archetypes.profiler import profile_page
                profile = profile_page(page, snapshot=snap)
                snap.site_profile = profile.to_dict()
                snap.lang, snap.is_rtl = profile.lang, profile.is_rtl
            except DOM_PROBE_ERRORS as exc:
                log.debug("PERCEPTION_PROFILE_FAILED error=%r", exc)
        return snap

    @staticmethod
    def resolve_locator(page: Page, el: PerceivedElement) -> Locator:
        """Resolves a PerceivedElement back to a live Playwright Locator (frame-aware)."""
        root: Page | Frame = page
        if el.frame_path:
            hint = el.frame_path[0]
            for frame in page.frames:
                if frame == page.main_frame:
                    continue
                if frame.name == hint or frame.url == hint:
                    root = frame
                    break
        # Playwright CSS selectors automatically pierce open shadow roots.
        return root.locator(el.selector).first

    @staticmethod
    def format_inventory(elements: list[PerceivedElement], limit: int = 50) -> str:
        lines = [f"{'REF':<6} │ {'ROLE':<12} │ {'CONTAINER':<18} │ {'NAME':<32} │ {'SELECTOR'}"]
        lines.append("─" * 105)
        for el in elements[:limit]:
            name = (el.name[:29] + "...") if len(el.name) > 32 else el.name
            cont = (el.container[:15] + "...") if len(el.container) > 18 else el.container
            lines.append(f"[{el.ref:<4}] │ {el.role[:12]:<12} │ {cont:<18} │ {name:<32} │ {el.selector}")
        if len(elements) > limit:
            lines.append(f"... and {len(elements) - limit} more elements.")
        return "\n".join(lines)

    @staticmethod
    def _to_perceived(item: dict[str, Any], idx: int, frame_path: list[str]) -> PerceivedElement:
        return PerceivedElement(
            ref=f"e{idx}",
            index=idx,
            tag=item.get("tag", ""),
            role=item.get("role", ""),
            name=item.get("name", ""),
            selector=item.get("selector", ""),
            placeholder=item.get("placeholder", ""),
            value=item.get("value", ""),
            element_type=item.get("element_type", ""),
            container=item.get("container", "main"),
            frame_path=frame_path,
            in_shadow_dom=bool(item.get("in_shadow_dom", False)),
            is_unique_selector=bool(item.get("is_unique_selector", False)),
            aria_states=dict(item.get("aria_states", {})),
            bounding_box=dict(item.get("bounding_box", {})),
            is_visible=bool(item.get("is_visible", True)),
            is_enabled=bool(item.get("is_enabled", True)),
            attributes=dict(item.get("attributes", {})),
        )
