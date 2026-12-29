"""
Hugging Face Selectors Catalog
"""

HUGGINGFACE_SELECTORS = {
    "auth_indicators": [
        'button[aria-label*="user menu"]',
        'a[href*="/settings/profile"]',
        'img[alt*="avatar"]',
        'a[href^="/users/"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'input[name="username"]',
        'button:has-text("Sign in")',
    ],
    "search_input": [
        'input[placeholder*="Search models"]',
        'input[type="search"]',
        'input[placeholder*="Search"]',
    ],
    "models": [
        'article.overview-card-wrapper',
        'div[data-name="model-card"]',
        'a[href^="/"]:has(header)',
    ],
}
