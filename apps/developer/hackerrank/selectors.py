"""
HackerRank Selectors Catalog
"""

HACKERRANK_SELECTORS = {
    "auth_indicators": [
        'div.avatar',
        'a[href*="/profile/"]',
        'button[aria-label="Profile"]',
    ],
    "login_screen_markers": [
        'a[href*="/auth/login"]',
        'button:has-text("Log In")',
    ],
    "challenges": [
        'a.challenge-list-item',
        'div.challenges-list-view',
    ],
}
