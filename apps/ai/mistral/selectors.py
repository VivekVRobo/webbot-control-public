"""
Mistral Le Chat Selectors Catalog
"""

MISTRAL_SELECTORS = {
    "auth_indicators": [
        'button[aria-label*="User settings"]',
        'div[data-testid="user-profile"]',
        'button[aria-label*="Profile"]',
        'button[data-state="closed"]:has(span)',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'button:has-text("Sign in")',
        'input[type="email"]',
        'form[action*="login"]',
    ],
    "chat_input": [
        'textarea[placeholder*="Ask"]',
        'textarea[placeholder*="Le Chat"]',
        'textarea[placeholder*="Type"]',
        'textarea',
    ],
    "send_button": [
        'button[type="submit"]',
        'button[aria-label="Send message"]',
        'button:has(svg)',
    ],
    "responses": [
        'div[data-message-author-role="assistant"]',
        'div.prose',
        'div[class*="message-assistant"]',
    ],
    "stream_indicator": [
        'button[aria-label="Stop generation"]',
        'button:has-text("Stop")',
    ],
}
