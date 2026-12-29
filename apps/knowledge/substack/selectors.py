"""
Substack Selectors Catalog
"""

SUBSTACK_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="profile-dropdown-button"]',
        'a[href*="/account"]',
        'div.reader-avatar',
        'a:has-text("Dashboard")',
    ],
    "login_screen_markers": [
        'a[href*="/sign-in"]',
        'a:has-text("Sign in")',
    ],
    "search_input": [
        'input[type="search"]',
        'input[placeholder*="Search"]',
    ],
    "posts": [
        'div[data-testid="post-preview"]',
        'article',
        'h2',
    ],
}
