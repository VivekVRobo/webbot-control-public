"""
Postman Web Selectors Catalog
"""

POSTMAN_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="user-avatar-button"]',
        'div[data-testid="workspace-switcher"]',
        'div.user-menu',
        'button[aria-label="User profile"]',
        'div.sidebar-workspaces',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'button:has-text("Sign In")',
        'input[name="username"]',
        'form[action*="login"]',
    ],
    "workspaces": [
        'div[data-testid="workspace-card"]',
        'a[href*="/workspace/"]',
        'div.workspace-item',
    ],
    "search_input": [
        'input[placeholder*="Search"]',
        'input[data-testid="omni-search-input"]',
    ],
}
