"""
Replicate Selectors Catalog
"""

REPLICATE_SELECTORS = {
    "auth_indicators": [
        'button[aria-label="User navigation"]',
        'div[data-testid="user-menu"]',
        'a[href*="/account"]',
    ],
    "login_screen_markers": [
        'a[href*="/signin"]',
        'button:has-text("Sign in with GitHub")',
    ],
    "models": [
        'div[data-testid="model-card"]',
        'a[href*="/models/"]',
        'a[href^="/"][href*="/"]',
    ],
    "search_input": [
        'input[type="search"]',
        'input[placeholder*="Search models"]',
    ],
}
