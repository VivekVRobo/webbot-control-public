"""
Zoho CRM Selectors Catalog
"""

ZOHO_CRM_SELECTORS = {
    "auth_indicators": [
        'div.top-user-avatar',
        'div#top_user_profile',
        'a[href*="/crm/"]',
        'nav#main-navigation',
    ],
    "login_screen_markers": [
        'input#login_id',
        'button#nextbtn',
        'a[href*="accounts.zoho.com"]',
    ],
    "leads": [
        'table tbody tr',
        'a[data-crm-id]',
    ],
}
