"""
OneDrive Web Selectors Catalog
"""

ONEDRIVE_SELECTORS = {
    "auth_indicators": [
        'button#mectrl_main_trigger',
        'div#meControl',
        'div[data-automationid="od-nav-bar"]',
        'nav#LeftNav',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'input#i0116',
        'a[href*="login.live.com"]',
    ],
    "files": [
        'div[data-automationid="DetailsRow"]',
        'span[data-automationid="name"]',
    ],
}
