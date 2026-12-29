"""
ClickUp Selectors Catalog
"""

CLICKUP_SELECTORS = {
    "auth_indicators": [
        'div[data-test="user-profile-button"]',
        'div.cu-user-profile',
        'nav[data-test="left-nav"]',
        'div[data-test="sidebar-workspace-name"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'input[type="email"]',
        'button:has-text("Log In")',
    ],
    "new_task_button": [
        'button[data-test="create-task-menu__new-task-button"]',
        'button:has-text("New Task")',
        'button[aria-label="New Task"]',
    ],
    "task_title": [
        'input[data-test="task-row-new__input"]',
        'textarea[placeholder="Task Name"]',
        'input[placeholder="Task Name"]',
    ],
    "tasks": [
        'div[data-test="task-row"]',
        'div.cu-task-row',
        'span[data-test="task-row__name"]',
    ],
}
