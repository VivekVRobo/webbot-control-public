"""
Weights & Biases Selectors Catalog
"""

WANDB_SELECTORS = {
    "auth_indicators": [
        'button[data-test="user-profile-button"]',
        'div[data-test="user-avatar"]',
        'nav#sidebar-nav',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'input[name="password"]',
        'button:has-text("Log in")',
    ],
    "projects": [
        'div[data-test="project-card"]',
        'a[data-test="project-name"]',
    ],
}
