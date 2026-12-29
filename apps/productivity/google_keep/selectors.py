"""
Google Keep Selectors Catalog
"""

KEEP_SELECTORS = {
    "auth_indicators": [
        'a[aria-label*="Google Account"]',
        'div.gb_A',
        'div#gb',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'div#identifierNext',
        'a[href*="accounts.google.com/signin"]',
    ],
    "note_creator": [
        'div.notelist-item:has-text("Take a note")',
        'div[aria-label="Take a note…"]',
        'div[contenteditable="true"]',
    ],
    "notes": [
        'div.IZ65Hb-n0tg cohesion-layer-top',
        'div[role="listitem"]',
        'div.notelist-item',
    ],
}
