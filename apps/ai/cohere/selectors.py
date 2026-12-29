"""
Cohere Coral Selectors Catalog
"""

COHERE_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="user-profile-button"]',
        'div[data-testid="user-avatar"]',
        'a[href*="/settings"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'button:has-text("Log in")',
        'input[type="email"]',
    ],
    "chat_input": [
        'textarea[placeholder*="Ask anything"]',
        'textarea[placeholder*="Type a message"]',
        'textarea',
    ],
    "send_button": [
        'button[type="submit"]',
        'button[aria-label="Send message"]',
    ],
    "responses": [
        'div[data-testid="message-assistant"]',
        'div.markdown-body',
    ],
}
