"""
Webflow Selectors Catalog
"""

WEBFLOW_SELECTORS = {
    "auth_indicators": [
        'button[data-automation-id="user-menu-button"]',
        'div[data-automation-id="dashboard-header"]',
        'a[href*="/dashboard"]',
    ],
    "login_screen_markers": [
        'a[href*="/log-in"]',
        'button:has-text("Log in")',
        'input[type="email"]',
    ],
    "sites": [
        'div[data-automation-id="site-card"]',
        'a[data-automation-id="site-card-title"]',
    ],
}
