"""
Docker Hub Selectors Catalog
"""

DOCKERHUB_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="userProfileMenu"]',
        'a[href*="/u/"]',
        'div[data-testid="headerUserSection"]',
        'button[aria-label="User profile"]',
    ],
    "login_screen_markers": [
        'a[data-testid="signInLink"]',
        'a[href*="/login"]',
        'button:has-text("Sign In")',
    ],
    "search_input": [
        'input[data-testid="omniSearchInput"]',
        'input[type="search"]',
        'input[placeholder*="Search"]',
    ],
    "repo_cards": [
        'div[data-testid="repoCard"]',
        'a[data-testid="repositoryCardTitle"]',
        'div[data-testid="searchResultCard"]',
    ],
}
