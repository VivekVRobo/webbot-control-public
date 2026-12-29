"""
Vimeo Selectors Catalog
"""

VIMEO_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="header-user-menu"]',
        'div[data-testid="user-avatar"]',
        'a[href*="/manage/videos"]',
    ],
    "login_screen_markers": [
        'a[href*="/log_in"]',
        'input#email',
        'button:has-text("Log in")',
    ],
    "videos": [
        'div[data-testid="video-card"]',
        'a.video_item',
    ],
}
