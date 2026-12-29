"""
Todoist Selectors Catalog
"""

TODOIST_SELECTORS = {
    "auth_indicators": [
        'button[aria-label="Settings"]',
        'button[aria-label="User menu"]',
        'div[data-testid="app-navigation"]',
        'button.user_avatar',
    ],
    "login_screen_markers": [
        'a[href*="/auth/login"]',
        'input[type="email"]',
        'button:has-text("Log in")',
    ],
    "add_task_button": [
        'button.plus_add_button',
        'button:has-text("Add task")',
        'button[data-action-hint="task-add"]',
    ],
    "task_content_input": [
        'div[contenteditable="true"][aria-label="Task name"]',
        'div.task_editor__content_field',
        'p[data-placeholder="Task name"]',
    ],
    "task_submit": [
        'button[data-testid="task-editor-submit-button"]',
        'button:has-text("Add task")',
    ],
    "tasks": [
        'li[data-testid="task-list-item"]',
        'div.task_content',
        'div.task_list_item__content',
    ],
}
