"""
Jira Selectors Catalog
"""

JIRA_SELECTORS = {
    "auth_indicators": [
        'button[data-testid="atlassian-navigation--profile-button"]',
        'div[data-testid="software-board.board-area"]',
        'button#createGlobalItem',
        'button[data-testid="GlobalNavigation-create-button"]',
        'header[data-testid="atlassian-navigation"]',
    ],
    "login_screen_markers": [
        'input#username',
        'a[href*="/login"]',
        'button#login-submit',
        'form#form-login',
    ],
    "create_button": [
        'button#createGlobalItem',
        'button[data-testid="GlobalNavigation-create-button"]',
        'button:has-text("Create")',
    ],
    "summary_input": [
        'input[name="summary"]',
        'input#summary',
        'input[data-testid="issue-create.common.ui.fields.summary.input"]',
    ],
    "create_submit": [
        'button[data-testid="issue-create.common.ui.footer.create-button"]',
        'button#create-issue-submit',
        'button:has-text("Create")',
    ],
    "issues": [
        'div[data-testid="platform-board-kit.ui.card-container"]',
        'a[data-testid="issue.views.issue-details.issue-layout.issue-layout"]',
        'div[data-testid="software-board.board-container"] div[role="button"]',
    ],
}
