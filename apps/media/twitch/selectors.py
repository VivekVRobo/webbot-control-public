"""
Twitch Web Selectors Catalog
"""

TWITCH_SELECTORS = {
    "auth_indicators": [
        'button[data-a-target="user-menu-toggle"]',
        'div[data-a-target="user-display-name"]',
        'a[data-a-target="user-channel-link"]',
    ],
    "login_screen_markers": [
        'button[data-a-target="login-button"]',
        'button:has-text("Log In")',
    ],
    "streams": [
        'article[data-a-target="card-0"]',
        'div[data-target="directory-first-item"]',
        'a[data-a-target="preview-card-title-link"]',
    ],
    "search_input": [
        'input[data-a-target="tw-input"]',
        'input[placeholder*="Search"]',
    ],
}
