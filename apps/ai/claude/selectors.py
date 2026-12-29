"""
Anthropic Claude UI Selectors Registry
Comprehensive multi-tier fallback selectors for automating https://claude.ai
"""
from __future__ import annotations

CLAUDE_SELECTORS = {
    # ── Composer / Prompt Input ─────────────────────────────────────────────
    "composer": [
        'div[contenteditable="true"].ProseMirror',
        'div[aria-label="Write your prompt to Claude"]',
        'fieldset div[contenteditable="true"]',
        'div[data-placeholder="Reply to Claude..."]',
        'div[data-placeholder="How can Claude help you today?"]',
        'div.ProseMirror',
        'textarea[placeholder*="Claude"]',
    ],

    # ── Send / Submit Button ────────────────────────────────────────────────
    "send_button": [
        'button[aria-label="Send Message"]',
        'button[aria-label="Send message"]',
        'button:has(svg.lucide-arrow-up)',
        'button:has(svg[data-icon="arrow-up"])',
        'button[data-testid="send-button"]',
        'button:has(svg.lucide-corner-down-left)',
    ],

    # ── Streaming / Stop Generation Button ──────────────────────────────────
    "stop_button": [
        'button[aria-label="Stop Response"]',
        'button[aria-label="Stop response"]',
        'button:has(svg.lucide-square)',
        'button[data-testid="stop-button"]',
    ],

    # ── Response Messages ───────────────────────────────────────────────────
    "response_container": [
        'div[data-is-streaming="false"] .font-claude-message',
        'div.font-claude-message',
        'div.standard-markdown',
        'div.grid-cols-1 div[class*="font-user-message"] ~ div',
    ],
    "streaming_response": [
        'div[data-is-streaming="true"] .font-claude-message',
        'div.font-claude-message:last-child',
    ],
    "conversation_turn_user": [
        'div.font-user-message',
        'div[class*="font-user-message"]',
    ],
    "conversation_turn_assistant": [
        'div.font-claude-message',
        'div.standard-markdown',
    ],

    # ── Model Switcher ──────────────────────────────────────────────────────
    "model_selector": [
        'button[data-testid="model-selector-dropdown"]',
        'button:has-text("Claude 3.7")',
        'button:has-text("Claude 3.5")',
        'button:has-text("Claude 3")',
        'button[aria-haspopup="menu"]:has-text("Claude")',
    ],
    "model_options": [
        'div[role="menuitem"]',
        'button[role="menuitem"]',
        'div[data-testid*="model-option"]',
    ],

    # ── File Upload ─────────────────────────────────────────────────────────
    "file_input": [
        'input[type="file"]',
    ],
    "upload_button": [
        'button[aria-label="Upload Content"]',
        'button[aria-label="Add Content"]',
        'button:has(svg.lucide-paperclip)',
        'button:has(svg.lucide-plus)',
    ],

    # ── New Chat / History / Sidebar ────────────────────────────────────────
    "new_chat_button": [
        'a[href="/new"]',
        'button:has-text("Start new chat")',
        'button[aria-label="Start new chat"]',
        'button:has(svg.lucide-square-pen)',
    ],
    "sidebar_conversations": [
        'nav a[href*="/chat/"]',
        'a[href*="/chat/"]',
        'div[data-testid="recent-conversations"] a',
    ],

    # ── Auth Markers (Strictly verified account DOM) ────────────────────────
    "auth_indicators": [
        'button[aria-label="User account"]',
        'button[aria-label="Open user menu"]',
        'button:has(div.avatar)',
        'button:has(img[alt*="avatar" i])',
        'button:has(img[alt*="User" i])',
        'div[data-testid="user-menu-trigger"]',
        'nav button[data-testid*="user" i]',
        'nav button:has-text("Free")',
        'nav button:has-text("Pro")',
        'nav button:has-text("Max")',
        'aside button:has-text("Free")',
        'aside button:has-text("Pro")',
    ],
    "login_screen_markers": [
        'input[type="email"]',
        'button:has-text("Continue with Google")',
        'button:has-text("Send login code")',
        'button:has-text("Log in")',
        'a[href*="/login"]',
    ],
}
