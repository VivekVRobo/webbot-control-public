"""
Basecamp Selectors Catalog
"""

BASECAMP_SELECTORS = {
    "auth_indicators": [
        'a[data-testid="my-stuff-avatar"]',
        'div.nav__me',
        'a[href*="/projects"]',
        'header.nav',
    ],
    "login_screen_markers": [
        'input#username',
        'input#password',
        'a[href*="/signin"]',
    ],
    "projects": [
        'div.project-card',
        'a[data-bridge-title]',
        'a[href*="/projects/"]',
    ],
}
