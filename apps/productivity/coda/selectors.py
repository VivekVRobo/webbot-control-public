"""
Coda Selectors Catalog
"""

CODA_SELECTORS = {
    "auth_indicators": [
        'div[data-testid="user-profile-button"]',
        'div[aria-label*="account"]',
        'nav[data-testid="left-nav"]',
        'div[data-testid="workspace-switcher"]',
        'a[href*="/docs"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'input[type="email"]',
        'button:has-text("Sign in")',
        'form[action*="login"]',
    ],
    "create_doc_button": [
        'button[data-testid="create-doc-button"]',
        'button:has-text("New doc")',
        'div:has-text("New doc")',
    ],
    "search_input": [
        'input[placeholder*="Search"]',
        'input[data-testid="search-input"]',
    ],
    "doc_cards": [
        'div[data-testid="doc-card"]',
        'a[href*="/d/"]',
        'div[role="listitem"]',
    ],
}
