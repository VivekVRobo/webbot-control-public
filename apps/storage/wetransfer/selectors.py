"""
WeTransfer Selectors Catalog
"""

WETRANSFER_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="user-menu-button"]',
        'a[href*="/account"]',
    ],
    "login_screen_markers": [
        'button:has-text("Log in")',
        'a:has-text("Log in")',
        'input[type="email"]',
    ],
    "add_files_button": [
        'input[type="file"]',
        'button[aria-label="Upload files"]',
        'span:has-text("Upload files")',
    ],
    "email_to": [
        'input[placeholder*="Email to"]',
        'input[name="autosuggest"]',
    ],
}
