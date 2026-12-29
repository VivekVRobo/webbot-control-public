"""
Miro Selectors Catalog
"""

MIRO_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="profile-button"]',
        'div[data-testid="dashboard-header-user-menu"]',
        'div[data-testid="team-picker"]',
        'a[href*="/app/dashboard/"]',
    ],
    "login_screen_markers": [
        'input#email',
        'input#password',
        'a[href*="/login"]',
    ],
    "boards": [
        'div[data-testid="board-card"]',
        'a[data-testid="board-card-title"]',
    ],
    "new_board_button": [
        'button[data-testid="new-board-button"]',
        'div:has-text("New board")',
    ],
}
