"""
YouTube Studio Selectors Catalog
"""

YOUTUBE_SELECTORS = {
    "auth_indicators": [
        'button#avatar-btn',
        'ytcp-channel-switcher',
        'ytcp-navigation-drawer',
        'div#channel-title',
        'a[test-id="channel-title"]',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'div#identifierNext',
        'a[href*="accounts.google.com/signin"]',
    ],
    "create_button": [
        'ytcp-button#create-icon',
        'button:has-text("Create")',
    ],
    "videos": [
        'div#video-title-container',
        'a#video-title',
        'ytcp-video-row',
    ],
    "search_input": [
        'input#search-input',
        'input[placeholder*="Search"]',
    ],
}
