"""
Netlify Selectors Catalog
"""

NETLIFY_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="user-navigation"]',
        'div[data-testid="team-switcher"]',
        'a[href*="/teams/"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'input[type="email"]',
        'button:has-text("Log in with GitHub")',
    ],
    "sites": [
        'div[data-testid="site-card"]',
        'a[data-testid="site-card-title"]',
    ],
}
