"""
Mastodon Selectors Catalog
"""

MASTODON_SELECTORS = {
    "auth_indicators": [
        'div.navigation-bar__profile-account',
        'a.navigation-bar__profile-edit',
        'nav.navigation-bar',
    ],
    "login_screen_markers": [
        'a[href*="/auth/sign_in"]',
        'button:has-text("Log in")',
        'input#user_email',
    ],
    "toots": [
        'div.status__content',
        'article.status',
    ],
    "compose_input": [
        'textarea.autosuggest-textarea__textarea',
        'div[contenteditable="true"]',
    ],
}
