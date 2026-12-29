"""
Khan Academy Selectors Catalog
"""

KHAN_SELECTORS = {
    "auth_indicators": [
        'button[data-test-id="user-profile-button"]',
        'span[data-test-id="user-profile-name"]',
    ],
    "login_screen_markers": [
        'a:has-text("Log in")',
        'button:has-text("Log in")',
    ],
    "courses": [
        'a[data-test-id="topic-item"]',
        'div.subject-block',
    ],
}
