"""
Intercom Selectors Catalog
"""

INTERCOM_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="header-user-profile-button"]',
        'div[data-testid="left-nav-user-profile"]',
        'nav[aria-label="Navigation"]',
        'a[href*="/inbox"]',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'input[type="password"]',
        'a[href*="/signin"]',
    ],
    "conversations": [
        'div[data-testid="inbox-conversation-list-item"]',
        'div.conversation-part',
    ],
}
