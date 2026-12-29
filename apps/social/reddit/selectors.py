"""
Reddit Production Selectors Catalog
Supports modern Shreddit and Classic Reddit markup.
"""

REDDIT_SELECTORS = {
    "auth_indicators": [
        'button[aria-label*="User account menu"]',
        'button[aria-label*="Open profile menu"]',
        'header shreddit-async-loader[bundlename="user_drawer"]',
        'button#USER_DROPDOWN_ID',
        'div[aria-label*="Account"]',
        'span:has-text("Karma")',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'auth-flow-modal',
        'button:has-text("Log In")',
        'a:has-text("Log In")',
    ],
    "search_input": [
        'input[type="search"][name="q"]',
        'shreddit-search-box input',
        'input[placeholder*="Search"]',
        'input[name="q"]',
    ],
    "feed_posts": [
        'shreddit-post',
        'article',
        'div[data-testid="post-container"]',
    ],
}
