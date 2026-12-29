"""
Medium Selectors Catalog
"""

MEDIUM_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="headerProfileButton"]',
        'img[alt*="avatar"]',
        'a[href*="/@me"]',
        'a[href*="/write"]',
    ],
    "login_screen_markers": [
        'a[data-testid="headerSignInButton"]',
        'a:has-text("Sign in")',
    ],
    "search_input": [
        'input[data-testid="headerSearchInput"]',
        'input[placeholder*="Search"]',
    ],
    "articles": [
        'article',
        'div[data-testid="postPreview"]',
        'h2',
    ],
}
