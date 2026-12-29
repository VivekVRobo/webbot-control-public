"""
Coursera Selectors Catalog
"""

COURSERA_SELECTORS = {
    "auth_indicators": [
        'button[data-e2e="user-button"]',
        'div[data-testid="account-dropdown-button"]',
    ],
    "login_screen_markers": [
        'a[data-e2e="header-login-button"]',
        'button:has-text("Log In")',
    ],
    "search_input": [
        'input[placeholder*="What do you want to learn?"]',
        'input.react-autosuggest__input',
    ],
    "courses": [
        'h3.cds-119',
        'div[data-testid="course-card"]',
        'h3',
    ],
}
