"""
Google Docs Selectors Catalog
"""

DOCS_SELECTORS = {
    "auth_indicators": [
        'a[aria-label*="Google Account"]',
        'a[href*="SignOutOptions"]',
        'div.docs-homescreen-leftmenu',
        'div#docs-homescreen-doclist-header',
        'div.docs-homescreen-templates-gallery',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'div#identifierNext',
        'input[name="identifier"]',
        'a[href*="accounts.google.com/signin"]',
    ],
    "create_blank_doc": [
        'div[aria-label*="Blank document"]',
        'div[aria-label*="Blank"]',
        'div.docs-homescreen-templates-template',
        'div#docs-homescreen-templates-bar div[role="button"]',
    ],
    "doc_title": [
        'input.docs-title-input',
        'div.docs-title-input-label',
    ],
    "doc_editor": [
        'div.kix-appview-editor',
        'div.docs-texteventtarget-iframe',
        'div.kix-canvas-tile-content',
        'div[role="textbox"]',
    ],
    "search_input": [
        'input[aria-label="Search"]',
        'input[name="q"]',
        'input.gb_xe',
    ],
    "recent_docs": [
        'div.docs-homescreen-grid-item',
        'div.docs-homescreen-list-item',
        'div[role="listitem"]',
    ],
}
