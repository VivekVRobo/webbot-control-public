"""
ArtStation Selectors Catalog
"""

ARTSTATION_SELECTORS = {
    "auth_indicators": [
        'div.user-avatar',
        'a[href*="/myartstation"]',
    ],
    "login_screen_markers": [
        'a:has-text("Sign In")',
        'button:has-text("Sign In")',
    ],
    "artworks": [
        'div.project-card',
        'a[href*="/artwork/"]',
    ],
}
