"""
edX Selectors Catalog
"""

EDX_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="user-dropdown"]',
        'div.user-menu',
    ],
    "login_screen_markers": [
        'a:has-text("Sign in")',
        'button:has-text("Sign in")',
    ],
    "courses": [
        'div.discovery-card',
        'h3.line-clamp-2',
    ],
}
