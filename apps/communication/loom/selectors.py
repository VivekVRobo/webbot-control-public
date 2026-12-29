"""
Loom Selectors Catalog
"""

LOOM_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="user-profile-button"]',
        'div[data-testid="workspace-switcher"]',
        'a[href*="/my-videos"]',
        'nav[aria-label="Sidebar"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'button:has-text("Sign in")',
        'input[type="email"]',
    ],
    "record_button": [
        'button:has-text("Record a video")',
        'button[data-testid="record-video-button"]',
    ],
    "videos": [
        'div[data-testid="video-card"]',
        'a[href*="/share/"]',
    ],
}
