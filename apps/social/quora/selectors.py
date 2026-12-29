"""
Quora Selectors Catalog
"""

QUORA_SELECTORS = {
    "auth_indicators": [
        'div.q-box.qu-cursor--pointer:has(img)',
        'button[aria-label="Profile"]',
        'div.puppeteer_test_profile_icon',
    ],
    "login_screen_markers": [
        'input#email',
        'button:has-text("Login")',
        'div:has-text("Sign in with Google")',
    ],
    "search_input": [
        'input.q-input',
        'input[placeholder*="Search Quora"]',
    ],
    "questions": [
        'div.q-box.qu-borderBottom',
        'span.q-text.qu-dynamicFontSize--regular',
    ],
}
