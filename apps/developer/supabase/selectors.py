"""
Supabase Selectors Catalog
"""

SUPABASE_SELECTORS = {
    "auth_indicators": [
        'button[aria-label*="Account navigation"]',
        'div[data-testid="project-card"]',
        'div.profile-button',
        'nav[aria-label*="Projects"]',
        'a[href="/projects"]',
    ],
    "login_screen_markers": [
        'a[href*="/sign-in"]',
        'input[name="email"]',
        'button:has-text("Sign in")',
        'form[action*="login"]',
    ],
    "projects": [
        'a[href*="/project/"]',
        'div[data-testid="project-card"]',
    ],
    "search_input": [
        'input[placeholder*="Search"]',
        'input[type="search"]',
    ],
}
