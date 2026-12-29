"""
Asana Selectors Catalog
"""

ASANA_SELECTORS = {
    "auth_indicators": [
        'div.GlobalTopbar-userMenuButton',
        'div.Avatar',
        'div.Topbar-settingsMenuButton',
        'nav.Sidebar',
        'div[aria-label*="User settings"]',
    ],
    "login_screen_markers": [
        'a[href*="/login"]',
        'input[type="email"]',
        'form.LoginCard',
        'form[action*="login"]',
    ],
    "create_button": [
        'div.GlobalTopbar-createButton',
        'button:has-text("Create")',
        'button[aria-label*="Create"]',
    ],
    "task_name_input": [
        'textarea[placeholder="Task name"]',
        'input.TaskNameInput',
        'textarea.TaskName-input',
    ],
    "tasks": [
        'div.ItemRow',
        'div.TaskList-row',
        'div[data-testid="task-row"]',
    ],
    "search_input": [
        'input.SearchTypeahead-input',
        'input[placeholder*="Search"]',
    ],
}
