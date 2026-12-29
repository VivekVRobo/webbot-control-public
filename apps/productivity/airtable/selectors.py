"""
Airtable Selectors Catalog
"""

AIRTABLE_SELECTORS = {
    "auth_indicators": [
        'button[aria-label*="Account menu"]',
        'div[data-tutorial-selector-id="userMenuButton"]',
        'div#hyperbaseContainer',
        'div[data-testid="workspace-card"]',
        'a[href*="/account"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'input[name="email"]',
        'button:has-text("Sign in")',
        'form[action*="login"]',
    ],
    "bases": [
        'div[data-tutorial-selector-id="baseCard"]',
        'div.baseCard',
        'a[href*="/app"]',
    ],
    "search_input": [
        'input[placeholder*="Find a base"]',
        'input[aria-label*="Search"]',
        'input[type="search"]',
    ],
}
