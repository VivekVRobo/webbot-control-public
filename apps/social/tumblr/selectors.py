"""
Tumblr Selectors Catalog
"""

TUMBLR_SELECTORS = {
    "auth_indicators": [
        'button[aria-label="Account"]',
        'div[data-testid="account-button"]',
        'nav[aria-label="Account navigation"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'button:has-text("Log in")',
        'input[name="email"]',
    ],
    "posts": [
        'article',
        'div[data-testid="post-container"]',
    ],
}
