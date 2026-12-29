"""
CoinGecko Selectors Catalog
"""

COINGECKO_SELECTORS = {
    "auth_indicators": [
        'button[data-target="user-menu"]',
        'div.tw-avatar',
    ],
    "login_screen_markers": [
        'a:has-text("Sign In")',
        'button:has-text("Sign In")',
    ],
    "crypto_rows": [
        'table[data-scroll="true"] tbody tr',
        'table tbody tr',
    ],
}
