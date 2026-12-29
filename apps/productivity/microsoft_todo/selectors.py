"""
Microsoft To Do Selectors Catalog
"""

TODO_SELECTORS = {
    "auth_indicators": [
        'button#mectrl_main_trigger',
        'div#meControl',
        'nav#sidebar',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'input#i0116',
        'a[href*="login.live.com"]',
    ],
    "add_task_input": [
        'input[aria-label="Add a task"]',
        'input#addTaskInput',
        'input[placeholder="Add a task"]',
    ],
    "tasks": [
        'div[data-testid="task-item"]',
        'span.taskItem-title',
    ],
}
