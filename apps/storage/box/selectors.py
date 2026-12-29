"""
Box Web Selectors Catalog
"""

BOX_SELECTORS = {
    "auth_indicators": [
        'button[data-resin-target="user-menu"]',
        'div.user-menu',
        'a[href*="/folder/0"]',
        'nav#main-nav',
    ],
    "login_screen_markers": [
        'input#login-email',
        'input#password-login',
        'a[href*="/login"]',
    ],
    "files": [
        'div.item-list-row',
        'a.item-name-link',
    ],
}
