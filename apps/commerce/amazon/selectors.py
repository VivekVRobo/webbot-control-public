"""
Amazon Selectors Catalog
"""

AMAZON_SELECTORS = {
    "auth_indicators": [
        'span#nav-link-accountList-nav-line-1:not(:has-text("Hello, sign in"))',
        'a#nav-item-signout',
        'span:has-text("Deliver to")',
    ],
    "login_screen_markers": [
        'a#nav-link-accountList:has-text("Hello, sign in")',
        'input#ap_email',
        'input#ap_password',
    ],
    "search_input": [
        'input#twotabsearchtextbox',
        'input[name="field-keywords"]',
        'input[placeholder*="Search Amazon"]',
    ],
    "search_submit": [
        'input#nav-search-submit-button',
        'input[type="submit"][value="Go"]',
    ],
    "product_cards": [
        'div[data-component-type="s-search-result"]',
        'div.s-result-item',
        'h2.a-size-mini',
    ],
    "cart_button": [
        'a#nav-cart',
        'span#nav-cart-count',
    ],
}
