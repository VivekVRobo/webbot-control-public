"""
Revolut Web Selectors Catalog
"""

REVOLUT_SELECTORS = {
    "auth_indicators": [
        'div[data-testid="profile-widget"]',
        'div[data-testid="home-balance-widget"]',
        'nav#main-navigation',
    ],
    "login_screen_markers": [
        'input[type="tel"]',
        'a[href*="/start"]',
        'button:has-text("Log in")',
    ],
    "balance": [
        'div[data-testid="home-balance-widget"]',
        'h1',
    ],
}
