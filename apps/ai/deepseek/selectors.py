"""
DeepSeek AI UI Selectors Registry
Comprehensive multi-tier fallback selectors for automating https://chat.deepseek.com
"""
from __future__ import annotations

DEEPSEEK_SELECTORS = {
    # ── Composer / Prompt Input ─────────────────────────────────────────────
    "composer": [
        'textarea[placeholder*="DeepSeek"]',
        'textarea#chat-input',
        'textarea[placeholder*="Ask"]',
        'div[contenteditable="true"]',
        'textarea',
    ],

    # ── Send / Submit Button ────────────────────────────────────────────────
    "send_button": [
        'div[role="button"]:has(svg)',
        'button[type="submit"]',
        'div.ds-icon-button',
        'div[class*="send"]',
        'button[aria-label="Send"]',
    ],

    # ── Stop Generation Button ──────────────────────────────────────────────
    "stop_button": [
        'button:has-text("Stop")',
        'div[role="button"]:has(svg.stop)',
        'div[class*="stop-generating"]',
    ],

    # ── Response Messages ───────────────────────────────────────────────────
    "response_container": [
        'div.ds-markdown',
        'div[class*="ds-markdown"]',
        'div.markdown',
        'div[class*="message-content"]',
    ],
    "conversation_turn_user": [
        'div[class*="user-message"]',
        'div[class*="query"]',
    ],
    "conversation_turn_assistant": [
        'div.ds-markdown',
        'div[class*="ds-markdown"]',
    ],

    # ── DeepThink (R1 Reasoning) & Web Search Toggles ───────────────────────
    "deepthink_toggle": [
        'button:has-text("DeepThink")',
        'div:has-text("DeepThink (R1)")',
        'div[class*="deepthink"]',
    ],
    "search_toggle": [
        'button:has-text("Search")',
        'div:has-text("Search")',
        'div[class*="web-search"]',
    ],

    # ── New Chat / History / Sidebar ────────────────────────────────────────
    "new_chat_button": [
        'div:has-text("New chat")',
        'button:has-text("New chat")',
        'div[class*="new-chat"]',
        'a[href="/"]',
    ],
    "sidebar_conversations": [
        'div[class*="chat-item"]',
        'a[href*="/a/chat/s/"]',
        'div[class*="session-item"]',
        'div[class*="conversation-item"]',
    ],

    # ── Auth Markers (Strictly verified account DOM) ────────────────────────
    "auth_indicators": [
        'div[class*="avatar"]',
        'img[alt*="avatar" i]',
        'div[class*="user-profile"]',
        'div:has-text("Personal")',
        'div[data-testid="user-avatar"]',
    ],
    "login_screen_markers": [
        'button:has-text("Log in")',
        'a:has-text("Log in")',
        'button:has-text("Sign up")',
        'input[type="email"]',
        'input[placeholder*="email" i]',
        'input[placeholder*="phone" i]',
    ],
}
