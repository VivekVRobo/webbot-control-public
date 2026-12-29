"""
Freshdesk Selectors Catalog
"""

FRESHDESK_SELECTORS = {
    "auth_indicators": [
        'div[data-testid="user-profile"]',
        'button[aria-label="Profile"]',
        'nav#sidebar-nav',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'input[type="password"]',
        'a[href*="/login"]',
    ],
    "tickets": [
        'tr[data-testid="ticket-row"]',
        'a[data-testid="ticket-subject"]',
    ],
}
