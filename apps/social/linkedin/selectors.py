"""
LinkedIn Production Selectors Catalog
"""

LINKEDIN_SELECTORS = {
    "auth_indicators": [
        'img.global-nav__me-photo',
        'button[aria-label*="Open me menu"]',
        'nav.global-nav',
        'button#ember14',
        'div.share-box-feed-entry',
        'button:has-text("Start a post")',
    ],
    "login_screen_markers": [
        'input#session_key',
        'a[href*="/login"]',
        'form.login__form',
        'form.login-form',
        'a[data-tracking-control-name="guest_homepage-basic_nav-header-signin"]',
    ],
    "start_post_button": [
        'button:has-text("Start a post")',
        'button.artdeco-button:has-text("Start a post")',
        'div.share-box-feed-entry button',
    ],
    "post_editor": [
        'div.editor-content [role="textbox"]',
        'div[aria-label="Text editor for creating content"]',
        'div.ql-editor[role="textbox"]',
    ],
    "post_submit": [
        'button.share-actions__primary-action',
        'button:has-text("Post")',
        'div.share-box_actions button[type="button"]',
    ],
    "feed_posts": [
        'div.feed-shared-update-v2',
        'div[data-urn*="urn:li:activity"]',
        'div.feed-shared-update-v2__description',
    ],
    "search_input": [
        'input[aria-label*="Search"]',
        'input.search-global-typeahead__input',
        'input[placeholder="Search"]',
    ],
}
