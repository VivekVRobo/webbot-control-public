"""
AliExpress Selectors Catalog
"""

ALIEXPRESS_SELECTORS = {
    "auth_indicators": [
        'div.my-account--menu--title',
        'span.my-account--user--name',
    ],
    "login_screen_markers": [
        'span:has-text("Sign in")',
        'a:has-text("Sign in")',
    ],
    "search_input": [
        'input.search--keyword--15P08Ji',
        'input[placeholder*="search"]',
        'input[type="search"]',
    ],
    "items": [
        'div.multi--content--1zY_FXX',
        'h3.multi--titleText--nXeOvyr',
    ],
}
