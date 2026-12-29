"""
Pinterest Selectors Catalog
"""

PINTEREST_SELECTORS = {
    "auth_indicators": [
        'div[data-test-id="header-profile"]',
        'button[aria-label="Accounts and more options"]',
        'a[href*="/_saved/"]',
    ],
    "login_screen_markers": [
        'button[data-test-id="simple-login-button"]',
        'div:has-text("Log in")',
        'input#email',
    ],
    "search_input": [
        'input[data-test-id="search-box-input"]',
        'input[placeholder*="Search"]',
    ],
    "pins": [
        'div[data-test-id="pin"]',
        'div[data-test-id="pin-visual-wrapper"]',
    ],
}
