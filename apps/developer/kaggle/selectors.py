"""
Kaggle Selectors Catalog
"""

KAGGLE_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="user-avatar"]',
        'a[href*="/account"]',
        'img[alt*="avatar"]',
    ],
    "login_screen_markers": [
        'a[href*="/account/login"]',
        'button:has-text("Sign In")',
    ],
    "datasets": [
        'div[data-testid="dataset-card"]',
        'a[href*="/datasets/"]',
    ],
    "competitions": [
        'div[data-testid="competition-card"]',
        'a[href*="/competitions/"]',
    ],
}
