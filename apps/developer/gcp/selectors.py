"""
Google Cloud Console Selectors Catalog
"""

GCP_SELECTORS = {
    "auth_indicators": [
        'a[aria-label*="Google Account"]',
        'button[aria-label*="Google Account"]',
        'div.cfc-masthead',
        'button.cfc-switcher-button',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'div#identifierNext',
        'a[href*="accounts.google.com/signin"]',
    ],
    "search_input": [
        'input[aria-label*="Search products and resources"]',
        'input.cfc-masthead-search-input',
        'input[placeholder*="Search"]',
    ],
    "project_switcher": [
        'button.cfc-switcher-button',
        'span[aria-label*="Project"]',
    ],
}
