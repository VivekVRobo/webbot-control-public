"""
Microsoft OneNote Selectors Catalog
"""

ONENOTE_SELECTORS = {
    "auth_indicators": [
        'button#mectrl_main_trigger',
        'div#meControl',
        'div[data-automation-id="navigation-pane"]',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'input#i0116',
        'a[href*="login.live.com"]',
    ],
    "notebooks": [
        'div[data-automation-id="notebook-list-item"]',
        'a[href*="/onenote/"]',
    ],
}
