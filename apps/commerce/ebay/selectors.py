"""
eBay Selectors Catalog
"""

EBAY_SELECTORS = {
    "auth_indicators": [
        'button#gh-ug',
        'span#gh-ug:not(:has-text("Sign in"))',
        'a#gh-la',
    ],
    "login_screen_markers": [
        'span#gh-ug:has-text("Sign in")',
        'input#userid',
        'a[href*="/signin"]',
    ],
    "search_input": [
        'input#gh-ac',
        'input[type="text"][placeholder*="Search"]',
    ],
    "search_button": [
        'input#gh-btn',
        'button#gh-search-btn',
    ],
    "items": [
        'li.s-item',
        'div.s-item__info',
        'span[role="heading"]',
    ],
}
