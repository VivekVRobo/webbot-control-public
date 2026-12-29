"""
Google Gemini UI Selectors Registry
Comprehensive multi-tier fallback selectors for automating https://gemini.google.com
"""
from __future__ import annotations

GEMINI_SELECTORS = {
    # ── Composer / Prompt Input ─────────────────────────────────────────────
    "composer": [
        'div.ql-editor[contenteditable="true"]',
        'div[contenteditable="true"][aria-label*="Ask Gemini"]',
        'div[contenteditable="true"][aria-label*="prompt"]',
        'rich-textarea div[contenteditable="true"]',
        'div[contenteditable="true"]',
        'textarea[aria-label*="Gemini"]',
    ],

    # ── Send / Submit Button ────────────────────────────────────────────────
    "send_button": [
        'button[aria-label="Send message"]',
        'button[aria-label="Submit"]',
        'button.send-button',
        'button:has(mat-icon[fonticon="send"])',
        'button:has(span.mat-mdc-button-touch-target) ~ button',
        'button[aria-label*="Send"]',
    ],

    # ── Stop Generation Button ──────────────────────────────────────────────
    "stop_button": [
        'button[aria-label="Stop response"]',
        'button[aria-label="Stop generating"]',
        'button:has(mat-icon[fonticon="stop"])',
        'button:has-text("Stop")',
    ],

    # ── Response Messages ───────────────────────────────────────────────────
    "response_container": [
        'message-content.model-response-text',
        'model-response',
        'div.response-content',
        'div.model-response-text',
        'div[class*="response-container"]',
    ],
    "conversation_turn_user": [
        'user-query',
        'div.user-query-container',
        'div.query-content',
    ],
    "conversation_turn_assistant": [
        'message-content.model-response-text',
        'model-response',
        'div.response-content',
    ],

    # ── Model Switcher ──────────────────────────────────────────────────────
    "model_selector": [
        'button[data-test-id="bard-mode-menu-button"]',
        'button[aria-label*="Model"]',
        'button:has-text("2.0 Flash")',
        'button:has-text("1.5 Flash")',
        'button:has-text("1.5 Pro")',
        'button:has-text("Advanced")',
        'button:has(mat-icon[fonticon="arrow_drop_down"])',
    ],
    "model_options": [
        'button[role="menuitem"]',
        'div.mat-mdc-menu-panel button',
        'div[role="menu"] button',
        'mat-option',
    ],

    # ── File Upload ─────────────────────────────────────────────────────────
    "file_input": [
        'input[type="file"]',
    ],
    "upload_button": [
        'button[aria-label*="Upload image"]',
        'button[aria-label*="Add files"]',
        'button:has(mat-icon[fonticon="add_photo_alternate"])',
        'button:has(mat-icon[fonticon="attach_file"])',
    ],

    # ── New Chat / History / Sidebar ────────────────────────────────────────
    "new_chat_button": [
        'button[aria-label="New chat"]',
        'a[href="/app"]',
        'button:has-text("New chat")',
        'button:has(mat-icon[fonticon="add"])',
    ],
    "sidebar_conversations": [
        'a[data-test-id="conversation-title"]',
        'nav a[href*="/app/"]',
        'a.conversation-title',
        'div[data-test-id="recent-conversation-item"] a',
    ],

    # ── Auth Markers (Strictly verified account DOM) ────────────────────────
    "auth_indicators": [
        'a[aria-label*="Google Account"]',
        'button[aria-label*="Google Account"]',
        'img[alt*="Google Account" i]',
        'button:has(img[src*="googleusercontent.com"])',
    ],
    "login_screen_markers": [
        'a:has-text("Sign in")',
        'button:has-text("Sign in")',
        'input[type="email"]',
    ],
}
