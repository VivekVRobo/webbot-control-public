"""
Threads Selectors Catalog
"""

THREADS_SELECTORS = {
    "auth_indicators": [
        'svg[aria-label="Profile"]',
        'a[href*="/@"]',
        'div[data-pressable-container="true"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'div:has-text("Log in with Instagram")',
    ],
    "feed_posts": [
        'div[data-pressable-container="true"]',
        'span[dir="auto"]',
    ],
}
