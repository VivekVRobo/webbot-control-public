"""
PyPI Selectors Catalog
"""

PYPI_SELECTORS = {
    "auth_indicators": [
        'a[href*="/user/"]',
        'button[aria-label="Profile"]',
        'a:has-text("Your projects")',
        'a[href="/manage/projects/"]',
    ],
    "login_screen_markers": [
        'a[href="/account/login/"]',
        'a:has-text("Log in")',
        'input#username',
    ],
    "search_input": [
        'input#search',
        'input[name="q"]',
        'input[placeholder*="Search projects"]',
    ],
    "package_snippets": [
        'ul.package-list li',
        'a.package-snippet',
        'span.package-snippet__name',
    ],
}
