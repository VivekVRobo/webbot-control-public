"""
Microsoft Teams Selectors Catalog
"""

TEAMS_SELECTORS = {
    "auth_indicators": [
        'button#personDropdown',
        'button[data-tid="person-dropdown-trigger"]',
        'div[data-tid="app-bar"]',
        'div#left-rail',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'input#i0116',
        'a[href*="login.microsoftonline.com"]',
    ],
    "chat_input": [
        'div[data-tid="ckeditor-replyConversation"] div[contenteditable="true"]',
        'div[role="textbox"][aria-label*="Type a message"]',
        'div.ck-editor__editable',
    ],
    "send_button": [
        'button[data-tid="chatInput-send-button"]',
        'button[aria-label="Send"]',
    ],
    "messages": [
        'div[data-tid="chat-pane-message"]',
        'div.ui-chat__message__content',
    ],
}
