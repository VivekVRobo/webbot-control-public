"""
Salesforce Selectors Catalog
"""

SALESFORCE_SELECTORS = {
    "auth_indicators": [
        'button.branding-userProfile-button',
        'div.profileTrigger',
        'div.oneGlobalNav',
        'div#oneHeader',
        'span.profile-icon',
    ],
    "login_screen_markers": [
        'input#username',
        'input#password',
        'input#Login',
        'form#login_form',
    ],
    "global_search": [
        'button[aria-label*="Search"]',
        'input[placeholder*="Search"]',
    ],
    "records": [
        'table tbody tr',
        'a[data-refid="recordId"]',
    ],
}
