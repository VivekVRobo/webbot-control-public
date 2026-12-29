"""
Spotify Web Player Selectors Catalog
"""

SPOTIFY_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="user-widget-link"]',
        'button[data-testid="username-button"]',
        'figure[data-testid="user-widget-avatar"]',
    ],
    "login_screen_markers": [
        'button[data-testid="login-button"]',
        'button:has-text("Log in")',
        'a[href*="/login"]',
    ],
    "search_input": [
        'input[data-testid="search-input"]',
        'input[placeholder*="What do you want to play?"]',
    ],
    "tracks": [
        'div[data-testid="tracklist-row"]',
        'a[data-testid="internal-track-link"]',
    ],
}
