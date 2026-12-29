"""
Brevo Selectors Catalog
"""

BREVO_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="user-menu"]',
        'div[data-testid="header-user-profile"]',
        'nav#sidebar',
    ],
    "login_screen_markers": [
        'input#email',
        'input#password',
        'a[href*="/login"]',
    ],
    "campaigns": [
        'table tbody tr',
        'div.campaign-item',
    ],
}
