"""
Zoho Mail Selectors Catalog
"""

ZOHO_MAIL_SELECTORS = {
    "auth_indicators": [
        'div.zmUserArea',
        'span.zmUserName',
        'a[href*="/mail/"]',
        'div#zmTopNav',
    ],
    "login_screen_markers": [
        'input#login_id',
        'button#nextbtn',
        'a[href*="accounts.zoho.com"]',
    ],
    "compose_button": [
        'button:has-text("New Mail")',
        'button.zmComposeBtn',
    ],
    "mail_rows": [
        'div.zmListRow',
        'tr.zmMailItem',
    ],
}
