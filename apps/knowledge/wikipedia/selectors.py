"""
Wikipedia Selectors Catalog
"""

WIKIPEDIA_SELECTORS = {
    "auth_indicators": [
        'li#pt-userpage',
        'a[title*="user page"]',
        'nav#p-personal',
    ],
    "login_screen_markers": [
        'li#pt-login',
        'a:has-text("Log in")',
    ],
    "search_input": [
        'input#searchInput',
        'input[name="search"]',
        'input[type="search"]',
    ],
    "article_title": [
        'h1#firstHeading',
        'span.mw-page-title-main',
    ],
    "paragraphs": [
        'div#mw-content-text p',
        'div.mw-parser-output > p',
    ],
}
