"""
Google Drive Selectors Catalog
"""

DRIVE_SELECTORS = {
    "auth_indicators": [
        'a[aria-label*="Google Account"]',
        'div[aria-label*="Drive"]',
        'div.gb_A',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'div#identifierNext',
        'a[href*="accounts.google.com/signin"]',
    ],
    "new_button": [
        'button[aria-label*="New"]',
        'div[role="button"]:has-text("New")',
    ],
    "files": [
        'div[role="row"]',
        'div[data-target="doc"]',
        'div[role="gridcell"]',
    ],
    "search_input": [
        'input[aria-label="Search in Drive"]',
        'input[name="q"]',
    ],
}
