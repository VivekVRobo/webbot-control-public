"""
Azure Portal Selectors Catalog
"""

AZURE_SELECTORS = {
    "auth_indicators": [
        'button#mectrl_main_trigger',
        'div#mectrl_headerPicture',
        'div[data-telemetryname="TopNav-Profile"]',
        'nav#fxs-blade-nav',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'input#i0116',
        'a[href*="login.microsoftonline.com"]',
    ],
    "search_input": [
        'input[aria-label*="Search resources, services, and docs"]',
        'input.fxs-search-input',
        'input[placeholder*="Search"]',
    ],
    "resources": [
        'div.fxs-portal-service-item',
        'a.fxs-service-link',
    ],
}
