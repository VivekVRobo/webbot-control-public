"""
CoinMarketCap Selectors Catalog
"""

CMC_SELECTORS = {
    "auth_indicators": [
        'button[data-qa="user-profile-button"]',
        'div.sc-user-avatar',
    ],
    "login_screen_markers": [
        'button:has-text("Log In")',
        'a:has-text("Log In")',
    ],
    "crypto_rows": [
        'table.cmc-table tbody tr',
        'tr:has(td p[font-weight="semibold"])',
    ],
}
