"""
Gmail Production Selectors Catalog
"""

GMAIL_SELECTORS = {
    "auth_indicators": [
        'a[aria-label*="Google Account"]',
        'a[href*="SignOutOptions"]',
        'header[role="banner"] [role="button"][aria-label*="@"]',
        'div[gh="cm"]',
        'a[href*="mail.google.com"]',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'div#identifierNext',
        'input[name="identifier"]',
        'a[href*="accounts.google.com/signin"]',
    ],
    "compose_button": [
        'div[role="button"][gh="cm"]',
        'div[role="button"]:has-text("Compose")',
        'div.T-I.J-J5-Ji.T-I-KE.L3',
    ],
    "recipient_input": [
        'input[aria-label="To recipients"]',
        'input[peoplekit-id]',
        'textarea[name="to"]',
        'input[aria-label="To"]',
    ],
    "subject_input": [
        'input[name="subjectbox"]',
        'input[aria-label="Subject"]',
        'input[placeholder="Subject"]',
    ],
    "body_editor": [
        'div[role="textbox"][aria-label*="Message Body"]',
        'div[aria-label="Message Body"]',
        'div.Am.Al.editable',
    ],
    "send_button": [
        'div[role="button"][data-tooltip*="Send"]',
        'div[role="button"]:has-text("Send")',
        'div.T-I.J-J5-Ji.aoO.v7.T-I-atl.L3',
    ],
    "inbox_rows": [
        'tr.zA',
        'table[role="grid"] tr[role="row"]',
        'div[role="main"] tr',
    ],
    "search_input": [
        'input[aria-label="Search mail"]',
        'input[name="q"]',
        'form[role="search"] input',
    ],
}
