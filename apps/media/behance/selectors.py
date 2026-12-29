"""
Behance Selectors Catalog
"""

BEHANCE_SELECTORS = {
    "auth_indicators": [
        'div[data-testid="user-profile-button"]',
        'div.Avatar-avatar-nK5',
    ],
    "login_screen_markers": [
        'a:has-text("Log In")',
        'button:has-text("Log In")',
    ],
    "projects": [
        'div.ProjectCoverContent-root-s7z',
        'div.Cover-cover-enm',
    ],
}
