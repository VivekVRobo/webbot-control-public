"""
HuggingChat Selectors Catalog
"""

HUGGINGCHAT_SELECTORS = {
    "auth_indicators": [
        'button[aria-label*="user menu"]',
        'button:has-text("Settings")',
        'a[href*="/settings"]',
        'img[alt*="avatar"]',
    ],
    "login_screen_markers": [
        'button:has-text("Sign in with Hugging Face")',
        'a[href*="/login"]',
    ],
    "chat_input": [
        'textarea[placeholder*="Ask anything"]',
        'textarea[name="inputs"]',
        'textarea[placeholder*="Type"]',
        'textarea',
    ],
    "send_button": [
        'button[type="submit"]',
        'button[aria-label="Send"]',
        'button:has(svg)',
    ],
    "responses": [
        'div[data-role="assistant"]',
        'div.prose',
        'div[class*="message-assistant"]',
    ],
    "stream_indicator": [
        'button:has-text("Stop generating")',
        'button[aria-label="Stop generating"]',
    ],
}
