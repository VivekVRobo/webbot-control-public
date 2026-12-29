"""
Perplexity AI UI Selectors Registry
Comprehensive multi-tier fallback selectors for automating https://perplexity.ai
"""
from __future__ import annotations

SELECTORS = {
    # ── Composer / Prompt Input ─────────────────────────────────────────────
    "composer": [
        'textarea[placeholder*="Ask"]',
        'textarea[placeholder*="ask"]',
        'div[contenteditable="true"]',
        'textarea',
        'input[type="text"]',
    ],

    # ── Send / Submit Button ────────────────────────────────────────────────
    "send_button": [
        'button[type="submit"]',
        'button[aria-label="Submit"]',
        'button[aria-label*="Send"]',
        'button:has(svg.lucide-arrow-right)',
        'button:has-text("Send")',
    ],

    # ── Stop Generation Button ──────────────────────────────────────────────
    "stop_button": [
        'button[aria-label="Stop"]',
        'button:has(svg.lucide-square)',
        'button:has-text("Stop")',
    ],

    # ── Response Messages ───────────────────────────────────────────────────
    "response_container": [
        'div[class*="prose"]',
        'div.markdown',
        'div[class*="response"]',
        'div[class*="answer"]',
        'div[class*="message"]',
    ],

    # ── Focus Selector (Perplexity Core Search Focus) ───────────────────────
    "focus_button": [
        'button[aria-label*="Focus"]',
        'button:has-text("Focus")',
        'button:has(svg.lucide-sliders-horizontal)',
        'button:has(svg.lucide-sliders)',
    ],
    "focus_options": [
        'div[role="menuitem"]',
        'div[role="option"]',
        'button[role="menuitem"]',
    ],

    # ── Pro / Copilot Toggle ────────────────────────────────────────────────
    "pro_toggle": [
        'button[aria-label*="Pro"]',
        'button:has-text("Pro")',
    ],

    # ── New Thread / History / Sidebar ──────────────────────────────────────
    "new_chat_button": [
        'button[aria-label="New Thread"]',
        'a[href="/"]',
        'button:has-text("New Thread")',
        'button:has(svg.lucide-plus)',
    ],
    "sidebar_conversations": [
        'a[href*="/search/"]',
        'nav a[href*="/search/"]',
        'div[data-testid="thread-item"] a',
    ],

    # ── Sources / Citations ─────────────────────────────────────────────────
    "sources": [
        'a[target="_blank"][href^="http"]',
        'div[class*="citation"]',
    ],

    # ── Auth Markers (Strictly verified account DOM) ────────────────────────
    "auth_indicators": [
        'button[aria-label="User menu"]',
        'button[aria-label="User Menu"]',
        'img[alt*="avatar" i]',
        'img[alt*="profile" i]',
        'button:has(img[referrerpolicy])',
        'a[href="/settings"]',
        'a[href*="/profile"]',
    ],
    "login_screen_markers": [
        'button:has-text("Sign Up")',
        'button:has-text("Log In")',
        'button:has-text("Sign in")',
        'a:has-text("Log In")',
        'a:has-text("Sign Up")',
        'a[href*="/login"]',
        'a[href*="/signup"]',
    ],
}
