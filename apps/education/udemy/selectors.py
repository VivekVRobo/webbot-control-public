"""
Udemy Selectors Catalog
"""

UDEMY_SELECTORS = {
    "auth_indicators": [
        'div[data-purpose="user-dropdown"]',
        'a[data-purpose="my-learning"]',
    ],
    "login_screen_markers": [
        'a[data-purpose="header-login"]',
        'button:has-text("Log in")',
    ],
    "search_input": [
        'input[data-purpose="search-input"]',
        'input[placeholder*="Search for anything"]',
    ],
    "courses": [
        'div.course-card-module--main-content--2XqiY',
        'h3[data-purpose="course-title-url"]',
    ],
}
