"""
Mural Selectors Catalog
"""

MURAL_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="user-avatar"]',
        'div[data-testid="workspace-header"]',
        'nav#sidebar',
    ],
    "login_screen_markers": [
        'input#email',
        'input#password',
        'a[href*="/signin"]',
    ],
    "murals": [
        'div[data-testid="mural-card"]',
        'a[data-testid="mural-title"]',
    ],
}
