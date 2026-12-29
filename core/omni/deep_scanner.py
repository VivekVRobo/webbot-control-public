"""
Omni Deep UI Scanner
Recursively scans, indexes, and fingerprints every visible and nested interactive element on any web page:
buttons, sub-menus, dropdowns, modals, tabs, toggles, form fields, and nested administrative settings.
"""
from __future__ import annotations

import enum
import logging
from dataclasses import dataclass, field

from playwright.sync_api import Page

log = logging.getLogger("core.omni.scanner")


class UIElementType(str, enum.Enum):
    BUTTON = "button"
    MENU_TRIGGER = "menu_trigger"
    MENU_ITEM = "menu_item"
    MODAL = "modal"
    MODAL_CLOSE = "modal_close"
    MODAL_ACTION = "modal_action"
    SETTING_TOGGLE = "setting_toggle"
    SETTING_INPUT = "setting_input"
    SETTING_SELECT = "setting_select"
    TAB = "tab"
    LINK = "link"
    GENERIC = "generic"


@dataclass
class UIElement:
    """Represents a discovered UI element with comprehensive metadata."""
    index: int
    element_type: UIElementType
    label: str
    tag: str
    role: str
    selector: str
    is_visible: bool = True
    is_enabled: bool = True
    current_value: str = ""
    is_checked: bool | None = None
    is_expanded: bool | None = None
    container: str = "main"
    sub_items: list[str] = field(default_factory=list)
    bounding_box: dict[str, float] = field(default_factory=dict)
    attributes: dict[str, str] = field(default_factory=dict)


class DeepUIScanner:
    """Universal DOM scanner capable of indexing 100% of interactive elements across any web app."""

    SCAN_SCRIPT = """() => {
        const results = [];
        const seen = new Set();

        function isVisible(el) {
            if (!el || el.nodeType !== 1) return false;
            const style = window.getComputedStyle(el);
            if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
            const rect = el.getBoundingClientRect();
            return rect.width > 0 && rect.height > 0;
        }

        function getAccessibleName(el) {
            const ariaLabel = el.getAttribute('aria-label');
            if (ariaLabel && ariaLabel.trim()) return ariaLabel.trim();

            const ariaLabelledBy = el.getAttribute('aria-labelledby');
            if (ariaLabelledBy) {
                const labelNode = document.getElementById(ariaLabelledBy);
                if (labelNode && labelNode.innerText) return labelNode.innerText.trim();
            }

            if (el.id) {
                const labelEl = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
                if (labelEl && labelEl.innerText) return labelEl.innerText.trim();
            }

            const parentLabel = el.closest('label');
            if (parentLabel && parentLabel.innerText) {
                return parentLabel.innerText.trim();
            }

            const title = el.getAttribute('title') || el.getAttribute('placeholder');
            if (title && title.trim()) return title.trim();

            const text = (el.innerText || el.textContent || '').trim().replace(/\\s+/g, ' ');
            if (text) return text.slice(0, 80);

            return el.getAttribute('name') || el.getAttribute('data-testid') || '';
        }

        function buildCssPath(el) {
            if (el.id) return `#${CSS.escape(el.id)}`;
            const testId = el.getAttribute('data-testid') || el.getAttribute('data-qa') || el.getAttribute('data-test');
            if (testId) return `[data-testid="${CSS.escape(testId)}"]`;

            const ariaLabel = el.getAttribute('aria-label');
            if (ariaLabel && ariaLabel.length < 50) {
                return `${el.tagName.toLowerCase()}[aria-label="${CSS.escape(ariaLabel)}"]`;
            }

            const name = el.getAttribute('name');
            if (name) return `${el.tagName.toLowerCase()}[name="${CSS.escape(name)}"]`;

            const tag = el.tagName.toLowerCase();
            const text = (el.innerText || el.textContent || '').trim();
            if (text && text.length > 0 && text.length < 40) {
                return `${tag}:has-text("${text.replace(/"/g, '\\\\"')}")`;
            }

            let path = tag;
            let parent = el.parentElement;
            if (parent && parent.id) {
                return `#${CSS.escape(parent.id)} > ${path}`;
            }
            return path;
        }

        function identifyContainer(el) {
            const modal = el.closest('[role="dialog"], [role="alertdialog"], .modal, .dialog, aside, [aria-modal="true"]');
            if (modal) {
                const heading = modal.querySelector('h1, h2, h3, h4, [role="heading"]');
                return heading ? `modal: ${heading.innerText.trim().slice(0, 30)}` : 'modal';
            }
            const nav = el.closest('nav, [role="navigation"], header, aside, .sidebar, #sidebar');
            if (nav) return 'navigation';
            const settings = el.closest('form, section, .settings, [data-panel="settings"]');
            if (settings) return 'settings';
            return 'content';
        }

        function collectAllNodes(root) {
            const nodes = [];
            function walk(node) {
                if (!node) return;
                if (node.nodeType === 1) {
                    nodes.push(node);
                    if (node.shadowRoot) {
                        for (const child of node.shadowRoot.childNodes) {
                            walk(child);
                        }
                    }
                }
                for (const child of node.childNodes) {
                    walk(child);
                }
            }
            walk(root);
            return nodes;
        }

        const allDomNodes = collectAllNodes(document.body || document.documentElement);

        // 1. Scan Buttons
        const buttonNodes = allDomNodes.filter(el => {
            const tag = el.tagName.toLowerCase();
            const role = el.getAttribute('role') || '';
            const type = (el.getAttribute('type') || '').toLowerCase();
            return tag === 'button' || role === 'button' || 
                   (tag === 'input' && (type === 'button' || type === 'submit')) ||
                   el.classList.contains('btn') || el.classList.contains('button');
        });
        for (const el of buttonNodes) {
            if (!isVisible(el) || seen.has(el)) continue;
            seen.add(el);

            const isModalClose = el.getAttribute('aria-label') === 'Close' || 
                                 el.classList.contains('close') || 
                                 el.innerText.trim() === '×' || 
                                 el.innerText.trim().toLowerCase() === 'cancel';
            
            const hasPopup = el.getAttribute('aria-haspopup') === 'true' || 
                             el.getAttribute('aria-haspopup') === 'menu' || 
                             el.classList.contains('dropdown-toggle');

            let type = 'button';
            if (isModalClose && el.closest('[role="dialog"], .modal')) {
                type = 'modal_close';
            } else if (hasPopup) {
                type = 'menu_trigger';
            }

            results.push({
                type: type,
                label: getAccessibleName(el),
                tag: el.tagName.toLowerCase(),
                role: el.getAttribute('role') || 'button',
                selector: buildCssPath(el),
                is_visible: true,
                is_enabled: !el.disabled,
                current_value: '',
                is_checked: null,
                is_expanded: el.getAttribute('aria-expanded') === 'true',
                container: identifyContainer(el),
                bounding_box: el.getBoundingClientRect()
            });
        }

        // 2. Scan Menus & Navigation items
        const menuNodes = allDomNodes.filter(el => {
            const tag = el.tagName.toLowerCase();
            const role = el.getAttribute('role') || '';
            return role === 'menuitem' || role === 'tab' || 
                   (tag === 'a' && (el.closest('nav, [role="navigation"], header, aside, .sidebar') || el.classList.contains('nav-link'))) ||
                   el.hasAttribute('data-menu-item');
        });
        for (const el of menuNodes) {
            if (!isVisible(el) || seen.has(el)) continue;
            seen.add(el);

            const role = el.getAttribute('role') || '';
            let type = 'menu_item';
            if (role === 'tab') type = 'tab';

            results.push({
                type: type,
                label: getAccessibleName(el),
                tag: el.tagName.toLowerCase(),
                role: role || 'menuitem',
                selector: buildCssPath(el),
                is_visible: true,
                is_enabled: !el.disabled,
                current_value: el.getAttribute('href') || '',
                is_checked: null,
                is_expanded: el.getAttribute('aria-expanded') === 'true',
                container: identifyContainer(el),
                bounding_box: el.getBoundingClientRect()
            });
        }

        // 3. Scan Settings & Controls (Toggles, Inputs, Comboboxes, Selects)
        const controlNodes = allDomNodes.filter(el => {
            const tag = el.tagName.toLowerCase();
            const role = el.getAttribute('role') || '';
            return tag === 'input' || tag === 'textarea' || tag === 'select' ||
                   role === 'switch' || role === 'checkbox' || role === 'combobox' || role === 'radio';
        });
        for (const el of controlNodes) {
            if (!isVisible(el) || seen.has(el)) continue;
            seen.add(el);

            const tag = el.tagName.toLowerCase();
            const inputType = (el.getAttribute('type') || '').toLowerCase();
            const role = el.getAttribute('role') || '';

            let type = 'setting_input';
            let isChecked = null;
            let val = el.value || '';

            if (role === 'switch' || inputType === 'checkbox' || role === 'checkbox') {
                type = 'setting_toggle';
                isChecked = el.checked || el.getAttribute('aria-checked') === 'true' || el.classList.contains('active') || el.classList.contains('checked');
            } else if (tag === 'select' || role === 'combobox' || inputType === 'radio' || role === 'radio') {
                type = 'setting_select';
                if (inputType === 'radio' || role === 'radio') {
                    isChecked = el.checked || el.getAttribute('aria-checked') === 'true';
                }
            }

            results.push({
                type: type,
                label: getAccessibleName(el),
                tag: tag,
                role: role || inputType || tag,
                selector: buildCssPath(el),
                is_visible: true,
                is_enabled: !el.disabled,
                current_value: val,
                is_checked: isChecked,
                is_expanded: el.getAttribute('aria-expanded') === 'true',
                container: identifyContainer(el),
                bounding_box: el.getBoundingClientRect()
            });
        }

        // 4. Scan Modals & Dialogs
        const dialogNodes = allDomNodes.filter(el => {
            const role = el.getAttribute('role') || '';
            return role === 'dialog' || role === 'alertdialog' || el.hasAttribute('aria-modal') ||
                   el.classList.contains('modal');
        });
        for (const el of dialogNodes) {
            if (!isVisible(el) || seen.has(el)) continue;
            seen.add(el);

            results.push({
                type: 'modal',
                label: getAccessibleName(el) || 'Modal Dialog',
                tag: el.tagName.toLowerCase(),
                role: el.getAttribute('role') || 'dialog',
                selector: buildCssPath(el),
                is_visible: true,
                is_enabled: true,
                current_value: '',
                is_checked: null,
                is_expanded: true,
                container: 'modal',
                bounding_box: el.getBoundingClientRect()
            });
        }

        return results;
    }"""

    @classmethod
    def scan_all(cls, page: Page) -> list[UIElement]:
        """Scans the current page DOM and returns every indexed interactive element."""
        import time
        for attempt in range(2):
            try:
                raw_elements = page.evaluate(cls.SCAN_SCRIPT)
                elements: list[UIElement] = []
                for i, data in enumerate(raw_elements):
                    elem_type = UIElementType(data.get("type", "generic"))
                    bbox = data.get("bounding_box", {})
                    rect = {
                        "x": round(bbox.get("x", 0)),
                        "y": round(bbox.get("y", 0)),
                        "width": round(bbox.get("width", 0)),
                        "height": round(bbox.get("height", 0)),
                    } if bbox else {}

                    elements.append(UIElement(
                        index=i + 1,
                        element_type=elem_type,
                        label=data.get("label", ""),
                        tag=data.get("tag", ""),
                        role=data.get("role", ""),
                        selector=data.get("selector", ""),
                        is_visible=data.get("is_visible", True),
                        is_enabled=data.get("is_enabled", True),
                        current_value=data.get("current_value", ""),
                        is_checked=data.get("is_checked"),
                        is_expanded=data.get("is_expanded"),
                        container=data.get("container", "main"),
                        bounding_box=rect,
                    ))
                log.info("OMNI_SCAN_COMPLETE url=%s count=%d", page.url, len(elements))
                return elements
            except Exception as exc:  # noqa: BLE001
                if attempt == 0 and "context was destroyed" in str(exc).lower():
                    time.sleep(1.5)
                    continue
                log.error("OMNI_SCAN_FAILED url=%s error=%r", page.url, exc)
                return []
        return []

    @classmethod
    def scan_buttons(cls, page: Page) -> list[UIElement]:
        """Filters all buttons, action triggers, and clickables."""
        all_items = cls.scan_all(page)
        return [e for e in all_items if e.element_type in (UIElementType.BUTTON, UIElementType.MODAL_ACTION, UIElementType.MODAL_CLOSE)]

    @classmethod
    def scan_menus(cls, page: Page) -> list[UIElement]:
        """Filters all navigation menus, triggers, and items."""
        all_items = cls.scan_all(page)
        return [e for e in all_items if e.element_type in (UIElementType.MENU_TRIGGER, UIElementType.MENU_ITEM, UIElementType.TAB)]

    @classmethod
    def scan_settings(cls, page: Page) -> list[UIElement]:
        """Filters all settings controls (toggles, switches, inputs, selects)."""
        all_items = cls.scan_all(page)
        return [e for e in all_items if e.element_type in (UIElementType.SETTING_TOGGLE, UIElementType.SETTING_INPUT, UIElementType.SETTING_SELECT)]

    @classmethod
    def scan_modals(cls, page: Page) -> list[UIElement]:
        """Detects active modals, dialog overlays, and drawers."""
        all_items = cls.scan_all(page)
        return [e for e in all_items if e.element_type == UIElementType.MODAL or e.container.startswith("modal")]
