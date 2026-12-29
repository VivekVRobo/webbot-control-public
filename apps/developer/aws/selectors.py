"""
AWS Management Console Selectors Catalog
"""

AWS_SELECTORS = {
    "auth_indicators": [
        'button#nav-usernameMenu',
        'span[data-testid="awsc-nav-account-menu-button"]',
        'div#nav-usernameMenu',
        'div[data-testid="account-detail-menu"]',
        'header#awsc-nav-header',
    ],
    "login_screen_markers": [
        'input#resolving_input',
        'input#username',
        'a[href*="signin.aws.amazon.com"]',
        'button#signin_button',
    ],
    "search_input": [
        'input[data-testid="awsc-concierge-input"]',
        'input#awsc-concierge-input',
        'input[placeholder*="Search"]',
    ],
    "services": [
        'div[data-testid="service-history-list"]',
        'div[data-testid="recently-visited-services"] a',
    ],
}
