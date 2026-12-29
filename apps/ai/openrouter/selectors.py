"""
OpenRouter Selectors Catalog
"""

OPENROUTER_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="user-profile-button"]',
        'div[data-testid="user-avatar"]',
        'a[href*="/keys"]',
        'button:has-text("Account")',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'button:has-text("Sign in")',
    ],
    "chat_input": [
        'textarea[placeholder*="Ask"]',
        'textarea[placeholder*="Type"]',
        'textarea',
    ],
    "models": [
        'div[data-testid="model-card"]',
        'a[href*="/models/"]',
    ],
}
