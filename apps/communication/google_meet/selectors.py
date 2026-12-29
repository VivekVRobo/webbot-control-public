"""
Google Meet Selectors Catalog
"""

MEET_SELECTORS = {
    "auth_indicators": [
        'a[aria-label*="Google Account"]',
        'button[aria-label*="Google Account"]',
        'div.gb_A',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'div#identifierNext',
        'a[href*="accounts.google.com/signin"]',
    ],
    "new_meeting_button": [
        'button:has-text("New meeting")',
        'button[aria-label*="New meeting"]',
        'div[role="button"]:has-text("New meeting")',
    ],
    "meeting_code_input": [
        'input[placeholder*="Enter a code"]',
        'input[aria-label*="code"]',
    ],
}
