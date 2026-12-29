"""
Framer Selectors Catalog
"""

FRAMER_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="user-profile-button"]',
        'div[data-testid="workspace-navigation"]',
        'a[href*="/projects"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'button:has-text("Log in")',
        'input[type="email"]',
    ],
    "projects": [
        'div[data-testid="project-card"]',
        'a[data-testid="project-title"]',
    ],
}
