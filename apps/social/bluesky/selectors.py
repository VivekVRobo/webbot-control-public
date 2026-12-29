"""
Bluesky Selectors Catalog
"""

BLUESKY_SELECTORS = {
    "auth_indicators": [
        'button[aria-label="Account"]',
        'a[aria-label="Profile"]',
        'div[data-testid="nav-profile-btn"]',
    ],
    "login_screen_markers": [
        'button:has-text("Sign in")',
        'a:has-text("Sign in")',
        'button:has-text("Create account")',
    ],
    "posts": [
        'div[data-testid="postThreadItem"]',
        'div[data-testid="contentHider-post"]',
    ],
    "new_post_button": [
        'button[aria-label="New post"]',
        'button:has-text("New Post")',
    ],
}
