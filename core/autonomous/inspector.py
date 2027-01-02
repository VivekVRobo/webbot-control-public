"""
Accessibility Tree & Interactive Element Harvester
Inspects any webpage and extracts all visible, interactive DOM elements with semantic metadata.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from playwright.sync_api import Page

from core.errors import DOM_PROBE_ERRORS

log = logging.getLogger("core.autonomous.inspector")


@dataclass
class InteractiveElement:
    """Represents a discovered interactive element on the page."""
    index: int
    tag: str
    role: str
    name: str
    selector: str
    placeholder: str = ""
    value: str = ""
    element_type: str = ""
    bounding_box: dict[str, float] = field(default_factory=dict)
    is_visible: bool = True
    is_enabled: bool = True
    attributes: dict[str, str] = field(default_factory=dict)


class PageInspector:
    """Discovers and catalogs all interactive elements on any webpage."""

    HARVEST_JS = """() => {
        const interactiveTags = ['button', 'a', 'input', 'textarea', 'select', 'details', 'summary'];
        const interactiveRoles = [
            'button', 'link', 'textbox', 'searchbox', 'combobox', 
            'checkbox', 'radio', 'tab', 'menuitem', 'switch', 'option'
        ];

        const elements = [];
        const seen = new Set();

        function isVisible(el) {
            if (!el || el.nodeType !== 1) return false;
            const style = window.getComputedStyle(el);
            if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
            const rect = el.getBoundingClientRect();
            return rect.width > 0 && rect.height > 0 && rect.bottom > 0 && rect.right > 0;
        }

        function buildUniqueSelector(el) {
            if (el.id) {
                return `#${CSS.escape(el.id)}`;
            }
            const testId = el.getAttribute('data-testid') || el.getAttribute('data-qa');
            if (testId) {
                return `[data-testid="${CSS.escape(testId)}"]`;
            }
            const ariaLabel = el.getAttribute('aria-label');
            if (ariaLabel) {
                return `${el.tagName.toLowerCase()}[aria-label="${CSS.escape(ariaLabel)}"]`;
            }
            const name = el.getAttribute('name');
            if (name) {
                return `${el.tagName.toLowerCase()}[name="${CSS.escape(name)}"]`;
            }
            const placeholder = el.getAttribute('placeholder');
            if (placeholder) {
                return `${el.tagName.toLowerCase()}[placeholder="${CSS.escape(placeholder)}"]`;
            }
            if (el.tagName.toLowerCase() === 'a' && el.getAttribute('href')) {
                const href = el.getAttribute('href');
                if (href.length < 50) {
                    return `a[href="${CSS.escape(href)}"]`;
                }
            }
            const text = (el.innerText || el.textContent || '').trim().replace(/\\s+/g, ' ');
            if (text && text.length > 0 && text.length < 40) {
                return `${el.tagName.toLowerCase()}:has-text("${text.replace(/"/g, '\\\\"')}")`;
            }
            // Fallback hierarchy
            let path = el.tagName.toLowerCase();
            let parent = el.parentElement;
            if (parent && parent.id) {
                return `#${CSS.escape(parent.id)} > ${path}`;
            }
            return path;
        }

        const candidateNodes = document.querySelectorAll(
            'button, a[href], input, textarea, select, [role], [contenteditable="true"], [tabindex]'
        );

        for (const el of candidateNodes) {
            if (!isVisible(el)) continue;
            if (seen.has(el)) continue;

            const tag = el.tagName.toLowerCase();
            const role = el.getAttribute('role') || (tag === 'a' ? 'link' : tag === 'button' ? 'button' : tag === 'input' ? (el.type || 'textbox') : '');
            const isContentEditable = el.getAttribute('contenteditable') === 'true' || el.contentEditable === 'true';

            const isInteractive = interactiveTags.includes(tag) || 
                                interactiveRoles.includes(role) || 
                                isContentEditable || 
                                el.hasAttribute('onclick') || 
                                (el.getAttribute('tabindex') && el.getAttribute('tabindex') !== '-1');

            if (!isInteractive) continue;
            seen.add(el);

            const rect = el.getBoundingClientRect();
            const text = (el.innerText || el.textContent || '').trim().replace(/\\s+/g, ' ');
            const ariaLabel = el.getAttribute('aria-label') || '';
            const name = ariaLabel || text.slice(0, 80) || el.getAttribute('name') || el.getAttribute('title') || '';
            const placeholder = el.getAttribute('placeholder') || '';
            const value = el.value || '';
            const elemType = el.getAttribute('type') || '';

            elements.push({
                tag: tag,
                role: role || (isContentEditable ? 'textbox' : tag),
                name: name,
                selector: buildUniqueSelector(el),
                placeholder: placeholder,
                value: value,
                element_type: elemType,
                bounding_box: {
                    x: Math.round(rect.x),
                    y: Math.round(rect.y),
                    width: Math.round(rect.width),
                    height: Math.round(rect.height)
                },
                is_visible: true,
                is_enabled: !el.disabled
            });
        }
        return elements;
    }"""

    @classmethod
    def inspect_page(cls, page: Page) -> list[InteractiveElement]:
        """Scans the page by delegating to unified PagePerceiver (shadow DOM + iframes + implicit roles)."""
        try:
            from core.autonomous.perception import PagePerceiver
            snapshot = PagePerceiver.capture(page, include_aria_snapshot=False, include_frames=True)
            items = [
                InteractiveElement(
                    index=el.index,
                    tag=el.tag,
                    role=el.role,
                    name=el.name,
                    selector=el.selector,
                    placeholder=el.placeholder,
                    value=el.value,
                    element_type=el.element_type,
                    bounding_box=el.bounding_box,
                    is_visible=el.is_visible,
                    is_enabled=el.is_enabled,
                    attributes=el.attributes,
                )
                for el in snapshot.elements
            ]
            log.info("PAGE_INSPECTED url=%s interactive_count=%d", page.url, len(items))
            return items
        except DOM_PROBE_ERRORS as exc:
            log.error("PAGE_INSPECTION_FAILED url=%s error=%r", page.url, exc)
            return []

    @classmethod
    def format_inventory(cls, elements: list[InteractiveElement], limit: int = 50) -> str:
        """Formats interactive elements into a clean, human-readable summary table."""
        lines = [f"{'IDX':<5} │ {'ROLE':<12} │ {'NAME / LABEL':<35} │ {'SELECTOR'}"]
        lines.append("─" * 90)
        for el in elements[:limit]:
            display_name = el.name[:32] + "..." if len(el.name) > 35 else el.name
            role = el.role[:10] if el.role else el.tag
            lines.append(f"[{el.index:<3}] │ {role:<12} │ {display_name:<35} │ {el.selector}")
        if len(elements) > limit:
            lines.append(f"... and {len(elements) - limit} more elements.")
        return "\n".join(lines)
