"""
Zendesk Selectors Catalog
"""

ZENDESK_SELECTORS = {
    "auth_indicators": [
        'button[data-test-id="header-profile-menu-button"]',
        'div[data-test-id="lotus-header-user-menu"]',
        'nav#main-nav',
        'div.main-nav',
    ],
    "login_screen_markers": [
        'input#user_email',
        'input#user_password',
        'input#sign-in-submit-button',
    ],
    "tickets": [
        'tr[data-test-id="view-ticket-row"]',
        'a[data-test-id="view-ticket-subject"]',
    ],
}
