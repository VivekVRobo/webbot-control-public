"""
Telegram Web (WebA / WebK) Selectors Catalog
"""

TELEGRAM_SELECTORS = {
    "auth_indicators": [
        'div.sidebar-header',
        'button.sidebar-header-button',
        'div.chat-list',
        'div.ChatList',
        'div#column-left',
        'button[title="Open menu"]',
    ],
    "login_screen_markers": [
        'canvas.qr-canvas',
        'button.login-button',
        'input[type="tel"]',
        'div.login-header',
        'div.auth-image',
    ],
    "search_input": [
        'input.input-search-input',
        'input[placeholder*="Search"]',
        'div.input-search input',
    ],
    "chat_input": [
        'div.input-message-input[contenteditable="true"]',
        'div#editable-message-text',
        'div[contenteditable="true"][data-peer-id]',
        'div.composer-input',
    ],
    "send_button": [
        'button.btn-send',
        'button[title="Send Message"]',
        'button.send',
    ],
    "messages": [
        'div.message-content',
        'div.Message',
        'div.text-content',
    ],
}
