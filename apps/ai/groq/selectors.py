"""
Groq Cloud Selectors Catalog
"""

GROQ_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="user-profile-button"]',
        'div[data-testid="user-avatar"]',
        'a[href*="/keys"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'button:has-text("Sign in")',
    ],
    "chat_input": [
        'textarea[placeholder*="Type a message"]',
        'textarea[placeholder*="Ask"]',
        'textarea',
    ],
    "send_button": [
        'button[type="submit"]',
        'button[aria-label="Send"]',
    ],
}
