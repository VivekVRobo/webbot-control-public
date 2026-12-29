"""
WhatsApp Web Selectors Catalog
Supports stable DOM attributes across WhatsApp Web releases.
"""

WHATSAPP_SELECTORS = {
    "auth_indicators": [
        'header [role="button"][aria-label*="Menu"]',
        'header [role="button"][aria-label*="New chat"]',
        'div[data-testid="chat-list"]',
        'div#side',
        'header [data-testid="menu-bar-chats"]',
    ],
    "login_screen_markers": [
        'canvas[aria-label*="Scan me"]',
        'div[data-testid="qrcode"]',
        'div[data-ref]',
        'canvas',
    ],
    "search_input": [
        'div[contenteditable="true"][data-tab="3"]',
        'div[role="textbox"][title*="Search"]',
        'div#side div[contenteditable="true"]',
    ],
    "chat_list": [
        'div[data-testid="chat-list"] > div',
        'div[role="listitem"]',
        'div#pane-side div[role="row"]',
    ],
    "message_input": [
        'footer div[contenteditable="true"][role="textbox"]',
        'div[data-testid="conversation-compose-box-input"]',
        'footer div[contenteditable="true"][data-tab="10"]',
    ],
    "send_button": [
        'button[data-testid="compose-btn-send"]',
        'span[data-icon="send"]',
        'button[aria-label="Send"]',
    ],
    "messages": [
        'div[data-testid="msg-container"]',
        'div.message-in, div.message-out',
        'div[role="row"] div.copyable-text',
    ],
}
