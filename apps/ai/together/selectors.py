"""
Together AI Selectors Catalog
"""

TOGETHER_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="user-profile-button"]',
        'div[data-testid="header-user-avatar"]',
        'a[href*="/settings"]',
    ],
    "login_screen_markers": [
        'a[href*="/signin"]',
        'button:has-text("Sign in")',
    ],
    "chat_input": [
        'textarea[placeholder*="Type a message"]',
        'textarea[placeholder*="Enter prompt"]',
        'textarea',
    ],
    "send_button": [
        'button[type="submit"]',
        'button[aria-label="Send"]',
    ],
}
