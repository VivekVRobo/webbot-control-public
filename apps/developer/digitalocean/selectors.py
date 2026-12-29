"""
DigitalOcean Cloud Console Selectors Catalog
"""

DIGITALOCEAN_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="account-menu"]',
        'div[data-testid="nav-user-menu"]',
        'a[href*="/droplets"]',
        'nav#main-nav',
    ],
    "login_screen_markers": [
        'input#email',
        'input#password',
        'a[href*="/login"]',
    ],
    "droplets": [
        'tr[data-testid="droplet-row"]',
        'div.droplet-item',
        'a[href*="/droplets/"]',
    ],
}
