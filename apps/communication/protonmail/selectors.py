"""
ProtonMail Selectors Catalog
"""

PROTON_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="heading:userdropdown"]',
        'button[aria-label="Open user dropdown"]',
        'nav[data-testid="navigation"]',
    ],
    "login_screen_markers": [
        'input#username',
        'input#password',
        'a[href*="/login"]',
    ],
    "new_message_button": [
        'button[data-testid="sidebar:compose"]',
        'button:has-text("New message")',
    ],
    "mail_rows": [
        'div[data-testid="item-row"]',
        'div.item-container',
    ],
}
