"""
Notion UI Selectors Registry
Comprehensive multi-tier fallback selectors for automating https://www.notion.so
"""
from __future__ import annotations

NOTION_SELECTORS = {
    # ── Auth Markers (Strictly verified account DOM) ────────────────────────
    "auth_indicators": [
        'div.notion-sidebar',
        'div[data-testid="sidebar"]',
        'div[role="navigation"]:has(span:has-text("Settings"))',
        'div.notion-topbar',
        'div.notion-user-menu',
        'div[role="button"]:has-text("Settings")',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'input#email',
        'a:has-text("Log in")',
        'button:has-text("Continue with email")',
        'button:has-text("Continue with Google")',
        'a[href*="/login"]',
        'a[href*="/signup"]',
    ],

    # ── New Page Creation ───────────────────────────────────────────────────
    "new_page_button": [
        'div.notion-sidebar [role="button"]:has-text("New page")',
        'div[role="button"][aria-label="New page"]',
        'div.notion-sidebar button:has(svg.plus)',
        'div[role="button"]:has-text("New page")',
        'div[role="button"]:has-text("Add a page")',
    ],

    # ── Page Content & Editor ───────────────────────────────────────────────
    "page_title": [
        'div.notion-page-content [contenteditable="true"]',
        'h1[contenteditable="true"]',
        'div[placeholder="Untitled"]',
        'div.notion-title-block [contenteditable="true"]',
        'div[data-content-editable-leaf="true"]',
    ],
    "page_body": [
        'div[placeholder="Type \'/\' for commands"]',
        'div[placeholder*="commands"]',
        'div.notion-page-content div[contenteditable="true"]:not(h1)',
        'div.notion-selectable[data-block-id]',
        'div.notion-page-content',
    ],
    "page_blocks": [
        'div.notion-selectable[data-block-id]',
        'div.notion-page-content div[data-block-id]',
    ],

    # ── Search / Quick Find ─────────────────────────────────────────────────
    "search_button": [
        'div[role="button"]:has-text("Search")',
        'div.notion-sidebar [role="button"]:has-text("Search")',
        'div[role="button"]:has-text("Quick Find")',
        'button[aria-label="Search"]',
    ],
    "search_input": [
        'input[placeholder*="Search"]',
        'input[placeholder*="Type to search"]',
        'input[type="text"][placeholder]',
    ],
    "search_results": [
        'div[role="dialog"] div[role="button"]:has(span)',
        'div.quick-find-menu div[role="button"]',
        'div[role="dialog"] a',
    ],

    # ── Sidebar Pages ───────────────────────────────────────────────────────
    "sidebar_pages": [
        'div.notion-sidebar [role="treeitem"]',
        'div.notion-outliner-team-nested-item',
        'div.notion-sidebar a[href^="/"]',
    ],
}
