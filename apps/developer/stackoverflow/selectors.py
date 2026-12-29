"""
Stack Overflow Selectors Catalog
"""

STACKOVERFLOW_SELECTORS = {
    "auth_indicators": [
        'a[href*="/users/"] img.avatar-me',
        'a.my-profile',
        'a[data-ga*="profile"]',
        'a[href*="/users/"] span.reputation-score',
    ],
    "login_screen_markers": [
        'a[href*="/users/login"]',
        'a:has-text("Log in")',
        'input#email',
    ],
    "search_input": [
        'input[name="q"]',
        'input.s-input__search',
        'input[placeholder*="Search"]',
    ],
    "question_summaries": [
        'div.s-post-summary',
        'div.question-summary',
        'a.s-link',
    ],
}
