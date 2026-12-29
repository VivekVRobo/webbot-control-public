"""
Mega Cloud Selectors Catalog
"""

MEGA_SELECTORS = {
    "auth_indicators": [
        'div.top-login-button.logged',
        'div.user-avatar-icon',
        'a[href*="/fm"]',
        'div.cloud-drive',
    ],
    "login_screen_markers": [
        'input#login-name-input',
        'input#login-password-input',
        'button:has-text("Log in")',
    ],
    "files": [
        'tr.fm-row',
        'span.file-block-title',
    ],
}
