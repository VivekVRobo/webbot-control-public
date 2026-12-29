"""
Poe Selectors Catalog
"""

POE_SELECTORS = {
    "auth_indicators": [
        'button[aria-label*="Profile"]',
        'div[class*="ChatSidebar_container"]',
        'button[class*="ChatMessageInput_sendButton"]',
        'a[href*="/settings"]',
    ],
    "login_screen_markers": [
        'button:has-text("Log in")',
        'a[href*="/login"]',
        'div[class*="WelcomeModal"]',
        'button:has-text("Sign up")',
    ],
    "chat_input": [
        'textarea[placeholder*="Talk to"]',
        'textarea[class*="ChatMessageInput_textInput"]',
        'textarea[placeholder*="Message"]',
        'textarea',
    ],
    "send_button": [
        'button[class*="ChatMessageSendButton_sendButton"]',
        'button[aria-label="Send message"]',
        'button:has(svg)',
    ],
    "responses": [
        'div[class*="ChatMessage_messageRow"]',
        'div[class*="Message_botMessageBubble"]',
        'div.Markdown_markdownContainer',
    ],
    "stream_indicator": [
        'button[class*="ChatStopButton"]',
        'button[aria-label*="Stop"]',
    ],
}
