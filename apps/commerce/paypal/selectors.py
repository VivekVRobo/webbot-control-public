"""
PayPal Selectors Catalog
"""

PAYPAL_SELECTORS = {
    "auth_indicators": [
        'a[data-name="logout"]',
        'a[href*="/myaccount/"]',
        'div[data-testid="balance-card"]',
        'a[href*="/signin"] ~ a[href*="/myaccount"]',
    ],
    "login_screen_markers": [
        'a[href*="/signin"]',
        'input#email',
        'button#btnNext',
        'a:has-text("Log In")',
    ],
    "balance": [
        'div[data-testid="balance-card"]',
        'span.vx_text-2',
    ],
    "activity": [
        'div[data-testid="activity-item"]',
        'li.vx_list-item',
    ],
}
