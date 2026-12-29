"""
Dribbble Selectors Catalog
"""

DRIBBBLE_SELECTORS = {
    "auth_indicators": [
        'div[data-testid="header-user-avatar"]',
        'a[href*="/account"]',
        'button[aria-label="User navigation"]',
    ],
    "login_screen_markers": [
        'a:has-text("Sign in")',
        'a:has-text("Log in")',
        'button:has-text("Sign in")',
    ],
    "search_input": [
        'input[data-testid="search-input"]',
        'input[placeholder*="Search"]',
    ],
    "shots": [
        'li.shot-thumbnail',
        'div[data-testid="shot-card"]',
    ],
}
