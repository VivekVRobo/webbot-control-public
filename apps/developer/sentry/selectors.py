"""
Sentry Selectors Catalog
"""

SENTRY_SELECTORS = {
    "auth_indicators": [
        'button[aria-label="User Menu"]',
        'div[data-test-id="sidebar-user-details"]',
        'nav[aria-label="Sidebar"]',
    ],
    "login_screen_markers": [
        'input#id_username',
        'input#id_password',
        'a[href*="/auth/login"]',
    ],
    "issues": [
        'li[data-test-id="group"]',
        'div[data-test-id="issue-title"]',
    ],
}
