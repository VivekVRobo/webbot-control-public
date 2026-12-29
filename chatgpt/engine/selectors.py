"""
ChatGPT Full-Capability Browser Automation — Expanded Selectors Registry

Production-grade multi-fallback CSS selector cascades for every ChatGPT UI element.
Each selector group has 3-6 fallback strategies to survive UI updates.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)


class SelectorNotFound(RuntimeError):
    pass


@dataclass(frozen=True)
class SelectorMatch:
    locator: Any
    strategy: str


class ChatGPTSelectors:
    """All UI knowledge lives here; callers receive semantic controls, never raw selectors.

    Selector groups are organized by capability:
      - Composer (prompt input)
      - Send button
      - New chat
      - Image results
      - Response reading
      - Model switcher
      - File upload
      - Code interpreter
      - Conversation sidebar
      - Stop/regenerate controls
      - Voice controls
      - Canvas/document mode
      - Memory management
      - Settings & account
    """

    # ── Tier 0: Core Composer & Submission ─────────────────────────────────
    composer_candidates = (
        ("id-prompt-textarea", "#prompt-textarea"),
        ("testid-composer", '[data-testid="prompt-textarea"]'),
        ("contenteditable", '[contenteditable="true"]'),
        ("role-textbox", '[role="textbox"]'),
        ("composer-textarea", 'textarea[placeholder*="Ask" i]'),
        ("composer-submit-area", 'textarea[data-composer-input]'),
        ("textarea", "textarea"),
        ("prosemirror", ".ProseMirror"),
    )
    send_candidates = (
        ("composer-submit", 'button[data-composer-submit]'),
        ("aria-send-msg", 'button[aria-label="Send message"]'),
        ("aria-send-i", 'button[aria-label*="Send" i]'),
        ("testid-send", '[data-testid="send-button"]'),
        ("title-send", 'button[title*="Send" i]'),
        ("form-submit", 'form button[type="submit"]'),
        ("svg-send", 'button:has(svg path[d*="M15.192"])'),
    )
    new_chat_candidates = (
        ("testid-new-chat", '[data-testid="create-new-chat-button"]'),
        ("aria-new-chat", 'a[aria-label*="New chat"], button[aria-label*="New chat"]'),
        ("title-new-chat", 'a[title*="New chat"], button[title*="New chat"]'),
        ("nav-new-chat", 'nav a[href="/"]'),
        ("sidebar-new-chat", '.sticky button:has-text("New chat")'),
    )

    # ── Tier 1: Response Reading ───────────────────────────────────────────
    response_message_candidates = (
        ("role-assistant-modern", '[data-message-role="assistant"]'),
        ("role-presentation", '[data-message-author-role="assistant"]'),
        ("h4-chatgpt-said", 'div:has(h4:has-text("ChatGPT said:"))'),
        ("h4-chatgpt-sibling", 'h4:has-text("ChatGPT said:") ~ div'),
        ("assistant-started", '[data-assistant-content-started]'),
        ("data-assistant-markdown", '[data-assistant-markdown]'),
        ("testid-conversation-turn", '[data-testid^="conversation-turn-"]'),
        ("article-assistant", 'article:has([data-message-author-role="assistant"]), article:has([data-message-role="assistant"])'),
        ("main-article", "main article"),
        ("agent-turn", '.agent-turn'),
    )
    response_text_candidates = (
        ("h4-chatgpt-said-text", 'h4:has-text("ChatGPT said:") ~ div'),
        ("data-assistant-markdown", '[data-assistant-markdown]'),
        ("assistant-role-markdown", '[data-message-role="assistant"] [data-assistant-markdown]'),
        ("assistant-stream-block", '[data-assistant-stream-block]'),
        ("markdown-body", ".markdown.prose"),
        ("result-streaming", '[data-message-author-role="assistant"] .markdown'),
        ("message-content", ".message-content"),
        ("whitespace-pre-wrap", '[data-message-author-role="assistant"] .whitespace-pre-wrap'),
        ("text-base", '[data-message-author-role="assistant"] .text-base'),
        ("main-markdown", "main .markdown"),
    )
    user_message_candidates = (
        ("role-user", '[data-message-author-role="user"]'),
        ("user-turn", '.user-turn'),
        ("testid-user-message", '[data-testid*="user-message"]'),
    )

    # ── Tier 1: Generation Controls ────────────────────────────────────────
    stop_candidates = (
        ("composer-stop-icon", 'button:has(span[data-composer-stop-icon]:not([hidden]))'),
        ("aria-stop-exact", 'button[aria-label="Stop generating"]'),
        ("aria-stop-i", 'button[aria-label*="Stop" i]:not([aria-label*="Send" i])'),
        ("testid-stop", '[data-testid="stop-button"]'),
        ("text-stop", 'button:has-text("Stop generating")'),
        ("text-stop-answering", 'button:has-text("Stop answering")'),
    )
    regenerate_candidates = (
        ("testid-regenerate", '[data-testid="regenerate-button"]'),
        ("aria-regenerate", 'button[aria-label*="Regenerate"]'),
        ("text-regenerate", 'button:has-text("Regenerate")'),
        ("title-regenerate", 'button[title*="Regenerate"]'),
    )
    edit_message_candidates = (
        ("testid-edit", '[data-testid="edit-message-button"]'),
        ("aria-edit", 'button[aria-label*="Edit message"]'),
        ("text-edit", 'button:has-text("Edit")'),
    )

    # ── Tier 2: Image Results ──────────────────────────────────────────────
    image_candidates = (
        ("blob-images", "main img[src^='blob:']"),
        ("oai-hosted", 'main img[src*="oaiusercontent.com"]'),
        ("dalle-images", 'main img[alt*="Generated" i]'),
        ("result-images", 'main [data-testid*="image"] img'),
        ("article-images", "main article img:not([width='24']):not([width='32'])"),
        ("main-images", "main img:not([width='24']):not([width='32'])"),
    )

    # ── Tier 3: Model Switcher ─────────────────────────────────────────────
    model_switcher_candidates = (
        ("testid-model-switcher", '[data-testid="model-switcher"]'),
        ("model-selector-dropdown", 'button[aria-haspopup="menu"]:has-text("GPT"), button[aria-haspopup="menu"]:has-text("4o")'),
        ("model-button", 'button:has-text("GPT-4o"), button:has-text("GPT-4"), button:has-text("o1")'),
        ("header-model-selector", 'header button[class*="model"], main > div > button:has-text("ChatGPT")'),
    )
    model_option_candidates = (
        ("role-menuitem", '[role="menuitem"], [role="option"]'),
        ("dropdown-option", 'li[data-testid*="model"], div[data-testid*="model"]'),
        ("model-item", '[class*="model-item"], [class*="ModelItem"]'),
    )

    # ── Tier 4: File Upload ────────────────────────────────────────────────
    file_upload_button_candidates = (
        ("testid-attach", '[data-testid="attach-button"], [data-testid="upload-button"]'),
        ("aria-attach", 'button[aria-label*="Attach"], button[aria-label*="Upload"]'),
        ("paperclip-button", 'button:has(svg path[d*="clip"]), button:has(svg[class*="attach"])'),
        ("input-file", 'input[type="file"]'),
        ("plus-button", 'button[aria-label*="Add"], button:has-text("+")'),
    )
    file_input_candidates = (
        ("input-file-hidden", 'input[type="file"]'),
        ("testid-file-input", '[data-testid="file-input"]'),
    )

    # ── Tier 5: Conversation Sidebar ───────────────────────────────────────
    sidebar_toggle_candidates = (
        ("testid-sidebar-toggle", '[data-testid="open-sidebar-button"], [data-testid="close-sidebar-button"]'),
        ("aria-sidebar", 'button[aria-label*="sidebar"], button[aria-label*="navigation"]'),
        ("hamburger", 'button[aria-label="Open sidebar"]'),
    )
    conversation_list_candidates = (
        ("nav-conversations", "nav ol li, nav ul li"),
        ("sidebar-links", 'nav a[href*="/c/"]'),
        ("conversation-items", '[data-testid*="conversation-list"] a'),
    )
    conversation_title_candidates = (
        ("conversation-link", 'nav a[href*="/c/"] span, nav a[href*="/c/"] div'),
        ("chat-title", '.overflow-hidden span.truncate'),
    )

    # ── Tier 6: Code Block Extraction ──────────────────────────────────────
    code_block_candidates = (
        ("pre-code", "pre code"),
        ("code-block-wrapper", '.code-block__code, [class*="code-block"] code'),
        ("hljs-code", "pre .hljs"),
        ("markdown-code", ".markdown pre"),
    )
    copy_code_button_candidates = (
        ("testid-copy", '[data-testid="copy-code-button"]'),
        ("aria-copy", 'button[aria-label*="Copy code"]'),
        ("text-copy", 'button:has-text("Copy code"), button:has-text("Copy")'),
    )

    # ── Tier 7: Thinking / Reasoning Indicators ───────────────────────────
    thinking_indicator_candidates = (
        ("thinking-text", 'button:has-text("Thinking"), span:has-text("Thinking")'),
        ("reasoning-toggle", '[data-testid*="thought"], [data-testid*="reasoning"]'),
        ("collapsible-thought", 'details summary:has-text("Thought")'),
    )

    # ── Tier 8: Voice / Audio Controls ─────────────────────────────────────
    voice_button_candidates = (
        ("testid-voice", '[data-testid="voice-button"]'),
        ("aria-voice", 'button[aria-label*="Voice"], button[aria-label*="voice"]'),
        ("microphone-button", 'button:has(svg path[d*="microphone"])'),
    )

    # ── Tier 9: Canvas / Artifact UI ───────────────────────────────────────
    canvas_panel_candidates = (
        ("testid-canvas", '[data-testid="canvas-panel"], [data-testid*="canvas"]'),
        ("canvas-container", '.canvas-container, [class*="canvas-panel"]'),
        ("artifact-panel", '[data-testid*="artifact"]'),
    )
    canvas_edit_button_candidates = (
        ("canvas-edit", 'button:has-text("Edit"), button[aria-label*="edit"]'),
    )

    # ── Tier 10: Memory & Settings ─────────────────────────────────────────
    settings_button_candidates = (
        ("testid-settings", '[data-testid="profile-button"], [data-testid="user-menu"]'),
        ("avatar-button", 'button:has(img[alt*="User"]), button[aria-label*="Settings"]'),
        ("account-menu", 'nav button:has(img)'),
    )

    # ── Tier 11: Error / Warning States ────────────────────────────────────
    error_banner_candidates = (
        ("error-message", 'div[class*="error-message"], div[class*="banner-error"]'),
        ("network-error", 'div[class*="error"]:has-text("Something went wrong")'),
        ("main-error-alert", 'main [role="alert"]:not(:empty)'),
        ("toast-error-alert", 'div[role="alert"][class*="toast"], div[role="alert"][class*="error"]'),
    )
    captcha_candidates = (
        ("cloudflare-turnstile", 'iframe[src*="challenges.cloudflare.com"]'),
        ("captcha-container", '#challenge-container, .cf-turnstile'),
        ("recaptcha", 'iframe[src*="recaptcha"]'),
    )

    # ── Tier 12: GPTs / Custom GPT UI ──────────────────────────────────────
    gpt_store_candidates = (
        ("explore-gpts", 'a[href*="/gpts"], button:has-text("Explore GPTs")'),
        ("gpt-link", 'a[href*="/g/"]'),
    )

    # ═════════════════════════════════════════════════════════════════════════
    # Selector Resolution Engine
    # ═════════════════════════════════════════════════════════════════════════

    @staticmethod
    def _find(page: Any, candidates: tuple[tuple[str, str], ...], *, last: bool = False,
              timeout: int = 0) -> SelectorMatch:
        """Resolves the first visible element from a cascade of selector strategies.

        Args:
            page: Playwright Page object
            candidates: Tuple of (strategy_name, css_selector) pairs
            last: If True, return the last matching element instead of the first
            timeout: Optional wait timeout in ms before attempting resolution
        """
        for name, selector in candidates:
            locator = page.locator(selector)
            try:
                count = locator.count()
                if count:
                    candidate = locator.nth(count - 1) if last else locator.first
                    if candidate.is_visible():
                        return SelectorMatch(candidate, name)
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue
        raise SelectorNotFound(f"No compatible selector found from {len(candidates)} strategies")

    @staticmethod
    def _find_all(page: Any, candidates: tuple[tuple[str, str], ...]) -> list[SelectorMatch]:
        """Resolves ALL visible elements from the first matching selector strategy."""
        for name, selector in candidates:
            locator = page.locator(selector)
            try:
                count = locator.count()
                if count:
                    matches = []
                    for i in range(count):
                        el = locator.nth(i)
                        try:
                            if el.is_visible():
                                matches.append(SelectorMatch(el, f"{name}[{i}]"))
                        except Exception as _exc:  # noqa: BLE001
                            log.debug("Skipping item after error: %r", _exc)
                            continue
                    if matches:
                        return matches
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue
        return []

    @staticmethod
    def _exists(page: Any, candidates: tuple[tuple[str, str], ...]) -> SelectorMatch | None:
        """Non-throwing version of _find. Returns None if not found."""
        try:
            for name, selector in candidates:
                locator = page.locator(selector)
                try:
                    count = locator.count()
                    if count:
                        candidate = locator.first
                        if candidate.is_visible():
                            return SelectorMatch(candidate, name)
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Skipping item after error: %r", _exc)
                    continue
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
        return None

    # ── Semantic Accessors ─────────────────────────────────────────────────

    # Core
    def composer(self, page: Any) -> SelectorMatch:
        return self._find(page, self.composer_candidates)

    def send_button(self, page: Any) -> SelectorMatch:
        return self._find(page, self.send_candidates)

    def new_chat(self, page: Any) -> SelectorMatch:
        return self._find(page, self.new_chat_candidates)

    def stop_button(self, page: Any) -> SelectorMatch | None:
        return self._exists(page, self.stop_candidates)

    def regenerate_button(self, page: Any) -> SelectorMatch | None:
        return self._exists(page, self.regenerate_candidates)

    def edit_message_button(self, page: Any) -> SelectorMatch | None:
        return self._exists(page, self.edit_message_candidates)

    # Images
    def latest_image(self, page: Any) -> SelectorMatch:
        return self._find(page, self.image_candidates, last=True)

    def image_count(self, page: Any) -> int:
        try:
            return int(page.evaluate("""() => {
                const sel = "main img[src^='blob:'], main img[src*='oaiusercontent.com'], main img[alt*='Generated' i], main [data-testid*='image'] img, main article img:not([width='24']):not([width='32'])";
                return document.querySelectorAll(sel).length;
            }"""))
        except Exception:  # noqa: BLE001
            for _, selector in self.image_candidates:
                try:
                    count = page.locator(selector).count()
                    if count:
                        return count
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Skipping item after error: %r", _exc)
                    continue
            return 0

    # Response Reading
    def assistant_messages(self, page: Any) -> list[SelectorMatch]:
        return self._find_all(page, self.response_message_candidates)

    def latest_assistant_message(self, page: Any) -> SelectorMatch:
        return self._find(page, self.response_message_candidates, last=True)

    def latest_response_text(self, page: Any) -> SelectorMatch:
        return self._find(page, self.response_text_candidates, last=True)

    def all_response_texts(self, page: Any) -> list[SelectorMatch]:
        return self._find_all(page, self.response_text_candidates)

    def user_messages(self, page: Any) -> list[SelectorMatch]:
        return self._find_all(page, self.user_message_candidates)

    # Model Switcher
    def model_switcher(self, page: Any) -> SelectorMatch | None:
        return self._exists(page, self.model_switcher_candidates)

    def model_options(self, page: Any) -> list[SelectorMatch]:
        return self._find_all(page, self.model_option_candidates)

    # File Upload
    def file_upload_button(self, page: Any) -> SelectorMatch | None:
        return self._exists(page, self.file_upload_button_candidates)

    def file_input(self, page: Any) -> SelectorMatch | None:
        """Hidden file input element for programmatic file upload."""
        for name, selector in self.file_input_candidates:
            locator = page.locator(selector)
            try:
                if locator.count() > 0:
                    return SelectorMatch(locator.first, name)
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue
        return None

    # Conversation Sidebar
    def sidebar_toggle(self, page: Any) -> SelectorMatch | None:
        return self._exists(page, self.sidebar_toggle_candidates)

    def conversation_list(self, page: Any) -> list[SelectorMatch]:
        return self._find_all(page, self.conversation_list_candidates)

    def conversation_titles(self, page: Any) -> list[SelectorMatch]:
        return self._find_all(page, self.conversation_title_candidates)

    # Code Blocks
    def code_blocks(self, page: Any) -> list[SelectorMatch]:
        return self._find_all(page, self.code_block_candidates)

    def copy_code_buttons(self, page: Any) -> list[SelectorMatch]:
        return self._find_all(page, self.copy_code_button_candidates)

    # Thinking / Reasoning
    def thinking_indicator(self, page: Any) -> SelectorMatch | None:
        return self._exists(page, self.thinking_indicator_candidates)

    # Canvas
    def canvas_panel(self, page: Any) -> SelectorMatch | None:
        return self._exists(page, self.canvas_panel_candidates)

    # Error States
    def error_banner(self, page: Any) -> SelectorMatch | None:
        return self._exists(page, self.error_banner_candidates)

    def captcha_challenge(self, page: Any) -> SelectorMatch | None:
        return self._exists(page, self.captcha_candidates)

    # Settings
    def settings_button(self, page: Any) -> SelectorMatch | None:
        return self._exists(page, self.settings_button_candidates)

    # GPTs
    def gpt_store_link(self, page: Any) -> SelectorMatch | None:
        return self._exists(page, self.gpt_store_candidates)
