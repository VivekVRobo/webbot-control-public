"""
Outlook Web Selectors Catalog
"""

OUTLOOK_SELECTORS = {
    "auth_indicators": [
        'button#mectrl_main_trigger',
        'div#meControl',
        'div[data-testid="app-header"]',
        'button[aria-label*="Account manager"]',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'input#i0116',
        'a[href*="login.live.com"]',
    ],
    "new_mail_button": [
        'button[data-testid="split-button-primaryAction"]',
        'button:has-text("New mail")',
        'button[aria-label="New mail"]',
    ],
    "to_input": [
        'div[aria-label="To"]',
        'div[role="combobox"][aria-label*="To"]',
    ],
    "subject_input": [
        'input[aria-label="Add a subject"]',
        'input[placeholder="Add a subject"]',
    ],
    "body_editor": [
        'div[role="textbox"][aria-label*="Message body"]',
        'div[aria-label="Message body"]',
    ],
    "send_button": [
        'button[aria-label="Send"]',
        'button[data-testid="send-button"]',
    ],
    "mail_rows": [
        'div[data-testid="mail-list-item"]',
        'div[role="option"]',
    ],
}
