"""
Trello Selectors Catalog
"""

TRELLO_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="header-member-menu-button"]',
        'nav[data-testid="header-container"]',
        'div[data-testid="workspace-boards-and-views-lists"]',
        'div.board-main-content',
        'div#header',
    ],
    "login_screen_markers": [
        'a[data-uuid*="login"]',
        'a[href*="/login"]',
        'input#user',
        'form#login-form',
    ],
    "boards": [
        'a[data-testid="board-tile"]',
        'a.board-tile',
        'div.board-tile',
    ],
    "add_card_button": [
        'button[data-testid="list-add-card-button"]',
        'a.open-card-composer',
        'span:has-text("Add a card")',
    ],
    "card_title_input": [
        'textarea[data-testid="list-card-composer-textarea"]',
        'textarea.list-card-composer-textarea',
    ],
    "card_submit": [
        'button[data-testid="list-card-composer-add-card-button"]',
        'input[value="Add card"]',
        'button:has-text("Add card")',
    ],
    "cards": [
        'a[data-testid="trello-card"]',
        'a.list-card',
        'div.list-card-details',
    ],
    "search_input": [
        'input[data-testid="header-search-input"]',
        'input[placeholder*="Search"]',
    ],
}
