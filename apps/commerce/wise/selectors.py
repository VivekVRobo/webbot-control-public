"""
Wise Selectors Catalog
"""

WISE_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="user-profile-button"]',
        'div[data-testid="balance-card"]',
        'nav#sidebar-navigation',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'button:has-text("Log in")',
        'input#email',
    ],
    "balances": [
        'div[data-testid="balance-card"]',
        'span[data-testid="balance-amount"]',
    ],
}
