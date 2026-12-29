"""
GitLab Selectors Catalog
"""

GITLAB_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="user-profile-menu-toggle"]',
        'img.gl-avatar-circle',
        'div.gl-new-dropdown-panel',
        'a[data-testid="user-avatar-link"]',
        'header.navbar-gitlab button[aria-label*="user"]',
    ],
    "login_screen_markers": [
        'input#user_login',
        'a[href*="/users/sign_in"]',
        'button[data-testid="sign-in-button"]',
        'form#new_user',
    ],
    "search_input": [
        'input#search',
        'input[data-testid="search-input"]',
        'input[placeholder*="Search or jump to"]',
    ],
    "projects": [
        'li.project-row',
        'div.gl-card',
        'a[data-testid="project-cell-name-link"]',
    ],
    "issues": [
        'li.issue',
        'div.issue-title',
        'a[data-testid="issuable-title-link"]',
    ],
}
