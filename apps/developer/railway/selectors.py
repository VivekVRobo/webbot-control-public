"""
Railway Dashboard Selectors Catalog
"""

RAILWAY_SELECTORS = {
    "auth_indicators": [
        'button[aria-label="Account Settings"]',
        'div[data-testid="workspace-menu"]',
        'a[href="/dashboard"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'button:has-text("Log in with GitHub")',
        'input[type="email"]',
    ],
    "projects": [
        'div[data-testid="project-card"]',
        'a[href*="/project/"]',
    ],
    "new_project_button": [
        'button:has-text("New Project")',
        'button[data-testid="new-project"]',
    ],
}
