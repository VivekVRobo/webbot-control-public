"""
Glassdoor Selectors Catalog
"""

GLASSDOOR_SELECTORS = {
    "auth_indicators": [
        'button[data-test="profile-menu-toggle"]',
        'div.profile-icon',
    ],
    "login_screen_markers": [
        'button:has-text("Sign In")',
        'a:has-text("Sign In")',
    ],
    "search_input": [
        'input[data-test="search-bar-keyword-input"]',
        'input#searchBar-jobTitle',
    ],
    "jobs": [
        'li[data-test="jobListing"]',
        'a[data-test="job-title"]',
    ],
}
