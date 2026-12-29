"""
Mailchimp Selectors Catalog
"""

MAILCHIMP_SELECTORS = {
    "auth_indicators": [
        'button[data-test-id="user-profile-button"]',
        'div[data-testid="header-user-menu"]',
        'nav[aria-label="Navigation"]',
        'a[href*="/campaigns"]',
    ],
    "login_screen_markers": [
        'input#username',
        'input#password',
        'a[href*="/login"]',
    ],
    "campaigns": [
        'tr[data-test-id="campaign-row"]',
        'a[data-test-id="campaign-title"]',
    ],
}
