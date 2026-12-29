"""
Evernote Web Selectors Catalog
"""

EVERNOTE_SELECTORS = {
    "auth_indicators": [
        'button#qa-NAV_USER_SHORTCUTS',
        'div#qa-NAV_USER',
        'nav#qa-NAV',
    ],
    "login_screen_markers": [
        'input#username',
        'input#password',
        'a[href*="/Login.action"]',
    ],
    "notes": [
        'div[data-testid="notes-list-item"]',
        'div.notes-list-item',
    ],
    "new_note_button": [
        'button#qa-NAV_NEW_NOTE',
        'button:has-text("New Note")',
    ],
}
