"""
Wix Selectors Catalog
"""

WIX_SELECTORS = {
    "auth_indicators": [
        'button[data-hook="user-avatar-btn"]',
        'div[data-hook="header-user-menu"]',
        'a[href*="/dashboard"]',
    ],
    "login_screen_markers": [
        'a[href*="/signin"]',
        'button:has-text("Log In")',
        'input#input_email',
    ],
    "sites": [
        'div[data-hook="site-card"]',
        'h3[data-hook="site-name"]',
    ],
}
