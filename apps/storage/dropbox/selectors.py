"""
Dropbox Web Selectors Catalog
"""

DROPBOX_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="profile-photo-button"]',
        'div[data-testid="account-menu-button"]',
        'nav#side-nav',
        'a[href*="/home"]',
    ],
    "login_screen_markers": [
        'input[name="login_email"]',
        'input[type="password"]',
        'a[href*="/login"]',
    ],
    "files": [
        'tr[data-testid="file-row"]',
        'a[data-testid="file-name"]',
        'div.browse-table-row',
    ],
}
