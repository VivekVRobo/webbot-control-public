"""
Slack Web Selectors Catalog
Robust selectors across workspace versions.
"""

SLACK_SELECTORS = {
    "auth_indicators": [
        '[data-qa="workspace_menu_button"]',
        '[data-qa="user-button"]',
        'button[data-qa="user_avatar_button"]',
        'nav[aria-label*="Workspaces"]',
        'button[data-qa="channel_sidebar_name"]',
    ],
    "login_screen_markers": [
        'input[name="email"]',
        'a[href*="/signin"]',
        'button[data-qa="signin_client_button"]',
        'input[data-qa="login_email"]',
    ],
    "message_input": [
        'div[data-qa="message_editor"] [role="textbox"]',
        'div[contenteditable="true"][aria-label*="Message"]',
        'div.ql-editor[role="textbox"]',
        'div[data-qa="texty_workspace_input"]',
    ],
    "send_button": [
        'button[data-qa="texty_send_button"]',
        'button[aria-label="Send message"]',
    ],
    "channels_list": [
        'div[data-qa="virtual-list-item"] [data-qa="channel_sidebar_name"]',
        'div[data-qa="channel_sidebar_name"]',
        'a[data-qa-channel-sidebar-channel-type]',
    ],
    "messages": [
        'div[data-qa="message_content"]',
        'div.c-message__body',
        'div[data-qa="virtual-list-item"] span[data-qa="message_body"]',
    ],
}
