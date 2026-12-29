"""
Google Sheets Selectors Catalog
"""

SHEETS_SELECTORS = {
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
    "create_blank_sheet": [
        'div[aria-label*="Blank spreadsheet"]',
        'div[aria-label*="Blank"]',
        'div.docs-homescreen-templates-template',
        'div#docs-homescreen-templates-bar div[role="button"]',
    ],
    "sheet_title": [
        'input.docs-title-input',
        'div.docs-title-input-label',
    ],
    "formula_bar": [
        'div#t-formula-bar-input div[contenteditable="true"]',
        'input#formula-bar',
        'div#t-formula-bar-input',
    ],
    "search_input": [
        'input[aria-label="Search"]',
        'input[name="q"]',
    ],
    "recent_sheets": [
        'div.docs-homescreen-grid-item',
        'div.docs-homescreen-list-item',
        'div[role="listitem"]',
    ],
}
