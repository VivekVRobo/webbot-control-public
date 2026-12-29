"""
Monday.com Selectors Catalog
"""

MONDAY_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="profile-button"]',
        'div[data-testid="workspace-navigation"]',
        'div#surface-app-left-panel',
        'div.navigation-item-component',
    ],
    "login_screen_markers": [
        'input[name="email"]',
        'button:has-text("Log in")',
        'a[href*="/login"]',
    ],
    "boards": [
        'div[data-testid="board-card"]',
        'div.board-name',
        'a[href*="/boards/"]',
    ],
    "new_item_input": [
        'input[placeholder*="Add item"]',
        'div.pulse-component',
        'input[placeholder*="Add Pulse"]',
    ],
}
