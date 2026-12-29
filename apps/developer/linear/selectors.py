"""
Linear UI Selectors Registry
Comprehensive multi-tier fallback selectors for automating https://linear.app
"""
from __future__ import annotations

LINEAR_SELECTORS = {
    # ── Auth Markers (Strictly verified account DOM) ────────────────────────
    "auth_indicators": [
        'div[data-testid="workspace-switcher"]',
        'div[data-testid="sidebar"]',
        'button[aria-label="User menu"]',
        'button:has(img[alt*="avatar" i])',
        'div[role="navigation"] a[href*="/inbox"]',
        'div[role="navigation"] a[href*="/my-issues"]',
    ],
    "login_screen_markers": [
        'a:has-text("Log in")',
        'button:has-text("Log in")',
        'input[type="email"]',
        'button:has-text("Continue with Google")',
        'a[href*="/login"]',
    ],

    # ── Create Issue ────────────────────────────────────────────────────────
    "create_issue_button": [
        'button[data-testid="create-issue-button"]',
        'button:has-text("New issue")',
        'button[aria-label="New issue"]',
        'button:has(svg.lucide-plus)',
    ],
    "issue_title_input": [
        'input[name="title"]',
        'input[placeholder="Issue title"]',
        'textarea[placeholder="Issue title"]',
        'div[data-testid="issue-create-title"] input',
        'input[type="text"][placeholder*="title" i]',
    ],
    "issue_description_editor": [
        'div[data-testid="editor"] [contenteditable="true"]',
        'div.ProseMirror[contenteditable="true"]',
        'div[contenteditable="true"][aria-label*="description" i]',
        'div[contenteditable="true"]',
    ],
    "submit_issue_button": [
        'button:has-text("Create issue")',
        'button[data-testid="issue-create-submit"]',
        'button[type="submit"]:has-text("Create")',
    ],

    # ── Issues List ─────────────────────────────────────────────────────────
    "issues_list": [
        'a[href*="/issue/"]',
        'div[role="row"]:has(a[href*="/issue/"])',
        'div[data-testid="issue-list-item"]',
    ],

    # ── Search / Command Palette ────────────────────────────────────────────
    "search_button": [
        'button:has-text("Search")',
        'button[aria-label*="Search"]',
        'input[placeholder*="Search or ask"]',
        'input[placeholder*="Search"]',
    ],
    "search_input": [
        'input[placeholder*="Search or ask"]',
        'input[placeholder*="Search"]',
        'input[type="text"]',
    ],
    "search_results": [
        'div[role="dialog"] a[href*="/issue/"]',
        'div[role="listbox"] [role="option"]',
    ],
}
