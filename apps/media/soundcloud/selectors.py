"""
SoundCloud Web Selectors Catalog
"""

SOUNDCLOUD_SELECTORS = {
    "auth_indicators": [
        'button[aria-label="User navigation"]',
        'div.header__userNav',
        'a[href*="/you/"]',
    ],
    "login_screen_markers": [
        'button:has-text("Sign in")',
        'a:has-text("Sign in")',
    ],
    "tracks": [
        'li.soundList__item',
        'a.soundTitle__title',
    ],
    "search_input": [
        'input[type="search"]',
        'input[placeholder*="Search"]',
    ],
}
