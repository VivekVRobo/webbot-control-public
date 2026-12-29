"""
Shopify Admin Selectors Catalog
"""

SHOPIFY_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="account-menu-button"]',
        'div[data-testid="store-name"]',
        'nav[aria-label="Navigation"]',
        'div#AppFrameTopBar',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'input#account_email',
        'button:has-text("Log in")',
    ],
    "orders_nav": [
        'a[href*="/orders"]',
        'span:has-text("Orders")',
    ],
    "products_nav": [
        'a[href*="/products"]',
        'span:has-text("Products")',
    ],
    "search_input": [
        'input[type="search"]',
        'input[placeholder*="Search"]',
    ],
}
