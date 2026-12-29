"""
Etsy Selectors Catalog
"""

ETSY_SELECTORS = {
    "auth_indicators": [
        'button[data-wt-menu-trigger="true"]',
        'a[href*="/your/account"]',
        'div.wt-menu',
    ],
    "login_screen_markers": [
        'button:has-text("Sign in")',
        'a:has-text("Sign in")',
        'button.select-signin',
    ],
    "search_input": [
        'input#global-enhancements-search-query',
        'input[placeholder*="Search for anything"]',
    ],
    "items": [
        'li.wt-list-unstyled',
        'div.v2-listing-card',
        'h3.v2-listing-card__title',
    ],
}
