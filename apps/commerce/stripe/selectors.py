"""
Stripe Dashboard Selectors Catalog
"""

STRIPE_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="header-user-menu"]',
        'div[data-testid="account-switcher"]',
        'nav[aria-label="Main"]',
        'span:has-text("Gross volume")',
        'a[href*="/dashboard"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'input[name="email"]',
        'button:has-text("Sign in")',
        'form[action*="login"]',
    ],
    "payments_table": [
        'table tbody tr',
        'div[data-testid="payments-list"]',
    ],
    "search_input": [
        'input[placeholder*="Search"]',
        'button[data-testid="search-button"]',
    ],
}
