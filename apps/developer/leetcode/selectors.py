"""
LeetCode Selectors Catalog
"""

LEETCODE_SELECTORS = {
    "auth_indicators": [
        'button#web-user-avatar',
        'div[data-cypress="UserAvatar"]',
        'a[href*="/profile/"]',
    ],
    "login_screen_markers": [
        'a[href*="/accounts/login/"]',
        'button:has-text("Sign In")',
        'input#id_login',
    ],
    "problems": [
        'div[role="row"]',
        'a[href*="/problems/"]',
    ],
    "search_input": [
        'input[placeholder*="Search questions"]',
        'input[type="text"]',
    ],
}
