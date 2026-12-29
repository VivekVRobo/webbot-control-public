"""
Yahoo Finance Selectors Catalog
"""

YAHOO_FINANCE_SELECTORS = {
    "auth_indicators": [
        'div#header-profile-menu',
        'a#header-signin-link:has-text("Sign in")',
    ],
    "login_screen_markers": [
        'a#header-signin-link',
        'input#login-username',
    ],
    "search_input": [
        'input#ybar-sbq',
        'input[placeholder*="Search for news, symbols or companies"]',
    ],
    "quotes": [
        'li.markets-item',
        'div[data-testid="quote-price"]',
    ],
}
