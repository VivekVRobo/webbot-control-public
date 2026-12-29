"""
Canva Selectors Catalog
"""

CANVA_SELECTORS = {
    "auth_indicators": [
        'button[aria-label*="Account settings"]',
        'button[aria-label*="User menu"]',
        'div[data-testid="header-user-menu"]',
        'button[aria-label*="Settings"]',
        'nav[aria-label*="Main"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'button:has-text("Log in")',
        'button:has-text("Sign up")',
    ],
    "create_design_button": [
        'button:has-text("Create a design")',
        'button[aria-label="Create a design"]',
        'a:has-text("Create a design")',
    ],
    "search_input": [
        'input[placeholder*="Search your content"]',
        'input[placeholder*="Search"]',
        'input[type="search"]',
    ],
    "designs": [
        'div[data-testid="design-card"]',
        'div[data-testid="thumbnail-card"]',
        'a[href*="/design/"]',
    ],
}
