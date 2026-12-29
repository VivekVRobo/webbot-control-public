"""
Render Dashboard Selectors Catalog
"""

RENDER_SELECTORS = {
    "auth_indicators": [
        'button[aria-label="User settings"]',
        'div[data-testid="user-profile-menu"]',
        'a[href*="/account"]',
        'nav[aria-label="Main"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'input[name="email"]',
        'button:has-text("Sign in")',
    ],
    "services": [
        'div[data-testid="service-row"]',
        'a[href*="/web/"]',
        'a[href*="/srv-"]',
    ],
    "new_button": [
        'button:has-text("New +")',
        'a:has-text("New +")',
    ],
}
