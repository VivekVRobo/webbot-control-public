"""
Vercel Selectors Catalog
"""

VERCEL_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="header-profile-menu-button"]',
        'div[data-testid="dashboard-project-card"]',
        'div[data-testid="user-avatar"]',
        'header[data-geist-header]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'input[name="email"]',
        'button:has-text("Continue with GitHub")',
        'form[action*="login"]',
    ],
    "projects": [
        'div[data-testid="dashboard-project-card"]',
        'a[data-testid="project-name"]',
        'div[data-testid="project-card"]',
    ],
    "search_input": [
        'input[data-testid="dashboard-search-input"]',
        'input[placeholder*="Search"]',
    ],
    "deployments": [
        'div[data-testid="deployment-item"]',
        'div[data-testid="deployment-card"]',
    ],
}
