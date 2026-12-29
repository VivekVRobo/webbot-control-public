"""
GitHub UI Selectors Registry
Comprehensive multi-tier fallback selectors for automating https://github.com
"""
from __future__ import annotations

GITHUB_SELECTORS = {
    # ── Auth Markers (Strictly verified account DOM) ────────────────────────
    "auth_indicators": [
        'button[aria-label="Open user navigation menu"]',
        'button[aria-label="Open user account menu"]',
        'header img.avatar-user',
        'header summary[aria-label="View profile and more"]',
    ],
    "login_screen_markers": [
        'input#login_field',
        'input#password',
        'input[name="commit"][value="Sign in"]',
        'form[action="/session"]',
    ],

    # ── Global Search ───────────────────────────────────────────────────────
    "search_button": [
        'button[aria-label="Search or jump to..."]',
        'button.header-search-button',
        'input[aria-label="Search or jump to..."]',
    ],
    "search_input": [
        'input[data-target="query-builder.input"]',
        'input#query-builder-test',
        'input[name="query-builder-test"]',
        'input[placeholder*="Search"]',
    ],
    "search_results": [
        'div[data-testid="results-list"] div.search-title',
        'div.repo-list-item',
        'div[data-testid="search-results"] a',
    ],

    # ── Repository Overview ─────────────────────────────────────────────────
    "repo_title": [
        'strong[itemprop="name"] a',
        'h1.public strong a',
        'span.author + span.mx-1 + strong a',
    ],
    "repo_about": [
        'p.f4.my-3',
        'div.BorderGrid-cell p',
        'div.f4.my-3',
    ],
    "repo_stars": [
        '#repo-stars-counter-star',
        'a[href$="/stargazers"] strong',
        'span#repo-stars-counter-star',
    ],
    "repo_forks": [
        '#repo-network-counter',
        'a[href$="/forks"] strong',
    ],

    # ── Issues ──────────────────────────────────────────────────────────────
    "issues_tab": [
        'a#issues-tab',
        'a[data-tab-item="i1issues-tab"]',
        'a[href$="/issues"]',
    ],
    "issue_list_items": [
        'h3 a[href*="/issues/"]',
        'a[id^="issue_"]',
        'div[data-testid="list-view-item"]',
        'div[id^="issue_"]',
        'div.js-issue-row',
    ],
    "new_issue_button": [
        'a[href$="/issues/new/choose"]',
        'a[href$="/issues/new"]',
        'a:has-text("New issue")',
    ],
    "issue_title_input": [
        'input#issue_title',
        'input[name="issue[title]"]',
        'input[aria-label="Title"]',
    ],
    "issue_body_textarea": [
        'textarea#issue_body',
        'textarea[name="issue[body]"]',
        'textarea[aria-label="Comment body"]',
    ],
    "submit_issue_button": [
        'button:has-text("Submit new issue")',
        'button[type="submit"]:has-text("Submit")',
    ],
}
