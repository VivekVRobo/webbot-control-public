"""
HubSpot Selectors Catalog
"""

HUBSPOT_SELECTORS = {
    "auth_indicators": [
        'button#navAccount-current-user',
        'div[data-component="HubSpotHeader"]',
        'a[href*="/contacts/"]',
        'div.nav-user-profile',
    ],
    "login_screen_markers": [
        'input#username',
        'input#password',
        'a[href*="app.hubspot.com/login"]',
    ],
    "contacts": [
        'table tbody tr',
        'a[data-test-id="contact-name"]',
    ],
}
