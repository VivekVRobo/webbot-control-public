"""
npm Registry Selectors Catalog
"""

NPM_SELECTORS = {
    "auth_indicators": [
        'img[alt*="avatar"]',
        'button[aria-label="User Menu"]',
        'a[href="/profile"]',
        'a[href*="/~"]',
    ],
    "login_screen_markers": [
        'a[href="/login"]',
        'a:has-text("Sign In")',
        'input[name="username"]',
    ],
    "search_input": [
        'input[type="search"]',
        'input[name="q"]',
        'input[placeholder*="Search packages"]',
    ],
    "package_items": [
        'section:has(h3)',
        'div[data-testid="search-results"] > div',
        'a[target="_self"]:has(h3)',
    ],
}
