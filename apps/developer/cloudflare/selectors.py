"""
Cloudflare Dashboard Selectors Catalog
"""

CLOUDFLARE_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="user-profile-button"]',
        'div[data-testid="account-selector"]',
        'nav[aria-label="Account navigation"]',
        'a[href*="/profile"]',
    ],
    "login_screen_markers": [
        'input#email',
        'input#password',
        'a[href*="/login"]',
    ],
    "zones": [
        'div[data-testid="zone-card"]',
        'a[data-testid="zone-name"]',
        'tr[data-testid="zone-row"]',
    ],
    "search_input": [
        'input[placeholder*="Search"]',
        'input[type="search"]',
    ],
}
