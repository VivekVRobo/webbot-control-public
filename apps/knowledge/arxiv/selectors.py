"""
arXiv Selectors Catalog
"""

ARXIV_SELECTORS = {
    "auth_indicators": [
        'a[href*="/user/"]',
        'a:has-text("My Papers")',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'a:has-text("Login")',
    ],
    "search_input": [
        'input[name="query"]',
        'input.input.is-small',
        'input[placeholder*="Search"]',
    ],
    "paper_results": [
        'li.arxiv-result',
        'p.list-title',
        'div.is-size-7',
    ],
}
