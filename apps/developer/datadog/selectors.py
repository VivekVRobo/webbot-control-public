"""
Datadog Selectors Catalog
"""

DATADOG_SELECTORS = {
    "auth_indicators": [
        'div[data-dd-action-name="user-avatar"]',
        'button[aria-label="User navigation"]',
        'nav#sidebar-navigation',
        'div.sidebar',
    ],
    "login_screen_markers": [
        'input#username',
        'input#password',
        'a[href*="/account/login"]',
    ],
    "dashboards": [
        'div[data-dd-action-name="dashboard-list-item"]',
        'a[href*="/dashboard/"]',
    ],
    "monitors": [
        'a[href*="/monitors/manage"]',
        'div.monitor-item',
    ],
}
