"""
Grok (xAI) Selectors Catalog
"""

GROK_SELECTORS = {
    "auth_indicators": [
        'button[aria-label*="Profile"]',
        'button[aria-label*="Account"]',
        'a[href*="/account"]',
        'div.profile-icon',
        'button[aria-label*="Settings"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'button:has-text("Sign in")',
        'a:has-text("Sign In")',
        'button:has-text("Log in with X")',
    ],
    "chat_input": [
        'textarea[placeholder*="Ask anything"]',
        'textarea[placeholder*="Grok"]',
        'textarea[placeholder*="Ask"]',
        'textarea',
    ],
    "send_button": [
        'button[aria-label*="Submit"]',
        'button[type="submit"]',
        'button[aria-label*="Send"]',
    ],
    "responses": [
        'div[data-message-author-role="assistant"]',
        'div.message-bubble',
        'div.prose',
    ],
    "stream_indicator": [
        'button[aria-label="Stop generating"]',
        'button[aria-label="Stop"]',
        'svg.animate-spin',
    ],
}
