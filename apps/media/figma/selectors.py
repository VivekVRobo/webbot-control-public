"""
Figma Web Selectors Catalog
"""

FIGMA_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="account-menu-button"]',
        'div[data-testid="file-browser-content"]',
        'button[aria-label*="Account"]',
        'div[class*="account_switcher"]',
        'div[data-testid="left-sidebar"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'input[name="email"]',
        'button:has-text("Log in")',
        'form[action*="login"]',
    ],
    "files": [
        'div[data-testid="tile-item"]',
        'a[href*="/file/"]',
        'a[href*="/design/"]',
    ],
    "search_input": [
        'input[data-testid="search-input"]',
        'input[placeholder*="Search"]',
    ],
    "new_design_button": [
        'button[data-testid="new-design-file-button"]',
        'button:has-text("Design file")',
    ],
}
