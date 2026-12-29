"""
WordPress Admin Selectors Catalog
"""

WORDPRESS_SELECTORS = {
    "auth_indicators": [
        'li#wp-admin-bar-my-account',
        'div#wpadminbar',
        'ul#adminmenu',
    ],
    "login_screen_markers": [
        'input#user_login',
        'input#user_pass',
        'input#wp-submit',
    ],
    "posts": [
        'tr.type-post',
        'a.row-title',
    ],
    "add_post_button": [
        'a.page-title-action:has-text("Add New")',
        'a[href*="post-new.php"]',
    ],
}
