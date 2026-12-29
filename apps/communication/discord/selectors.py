"""
Discord Web UI Selectors Registry
Comprehensive multi-tier fallback selectors for automating https://discord.com/app
"""
from __future__ import annotations

DISCORD_SELECTORS = {
    # ── Auth Markers (Strictly verified account DOM) ────────────────────────
    "auth_indicators": [
        'div[aria-label="User area"]',
        'div[class*="avatarWrapper"]',
        'div[class*="panels"] button',
        'nav[aria-label="Servers sidebar"]',
        'div[data-list-id="guildsnav"]',
    ],
    "login_screen_markers": [
        'input[name="email"]',
        'input[name="password"]',
        'div[class*="qrCode"]',
        'button:has-text("Log In")',
        'a[href*="/login"]',
    ],

    # ── Chat Composer ───────────────────────────────────────────────────────
    "chat_input": [
        'div[role="textbox"][aria-label*="Message"]',
        'div[role="textbox"]',
        'div[contenteditable="true"]',
    ],
    "message_items": [
        'li[id^="chat-messages-"]',
        'div[class*="messageContent"]',
        'li[class*="messageListItem"]',
    ],

    # ── Channels & Navigation ───────────────────────────────────────────────
    "channel_links": [
        'a[data-list-item-id^="channels___"]',
        'li[class*="channel"] a',
        'a[href*="/channels/"]',
    ],
    "server_icons": [
        'div[data-list-item-id^="guildsnav___"]',
        'div[role="treeitem"][data-list-item-id]',
    ],
}
