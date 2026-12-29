"""
TradingView Selectors Catalog
"""

TRADINGVIEW_SELECTORS = {
    "auth_indicators": [
        'button[data-name="header-user-menu-button"]',
        'div[data-role="user-avatar"]',
    ],
    "login_screen_markers": [
        'button:has-text("Sign in")',
        'a:has-text("Sign in")',
    ],
    "search_input": [
        'input[data-role="search-input"]',
        'button[aria-label="Search"]',
    ],
    "quotes": [
        'tr[data-row-key]',
        'div.ticker-row',
    ],
}
