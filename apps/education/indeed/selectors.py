"""
Indeed Selectors Catalog
"""

INDEED_SELECTORS = {
    "auth_indicators": [
        'div[data-gnav-element-name="Profile"]',
        'a[data-gnav-element-name="SignIn"]',
    ],
    "login_screen_markers": [
        'a:has-text("Sign in")',
        'button:has-text("Sign in")',
    ],
    "search_what": [
        'input#text-input-what',
        'input[name="q"]',
    ],
    "jobs": [
        'div.job_seen_beacon',
        'h2.jobTitle',
        'a.jcs-JobTitle',
    ],
}
