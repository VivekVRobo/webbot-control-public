"""
Google Calendar Selectors Catalog
"""

CALENDAR_SELECTORS = {
    "auth_indicators": [
        'a[aria-label*="Google Account"]',
        'div[role="main"]',
        'div[aria-label*="Calendar"]',
        'button[aria-label*="Support"]',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'div#identifierNext',
        'a[href*="accounts.google.com/signin"]',
    ],
    "create_button": [
        'div[role="button"]:has-text("Create")',
        'button:has-text("Create")',
        'div.T-I.J-J5-Ji.T-I-KE.L3',
    ],
    "title_input": [
        'input[aria-label="Add title and time"]',
        'input[aria-label="Add title"]',
        'input[placeholder="Add title"]',
    ],
    "save_button": [
        'button#xSaveBu',
        'button:has-text("Save")',
        'div[role="button"]:has-text("Save")',
    ],
    "events": [
        'div[role="button"][data-eventid]',
        'div.jptWS',
        'span[role="heading"]',
    ],
}
