"""
Confluence Selectors Catalog
"""

CONFLUENCE_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="atlassian-navigation--profile-button"]',
        'div[data-testid="navigation-apps-sidebar"]',
        'header[data-testid="atlassian-navigation"]',
    ],
    "login_screen_markers": [
        'input#username',
        'input#password',
        'a[href*="/login"]',
    ],
    "pages": [
        'a[data-testid="navigation-tree-node-title"]',
        'div.page-list-item',
    ],
}
