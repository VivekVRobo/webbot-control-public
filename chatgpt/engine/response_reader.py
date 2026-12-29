"""
ChatGPT Full-Capability Engine — Production Response Reader

Reads ChatGPT's text responses in real-time with streaming detection,
completion verification, markdown extraction, code block parsing, and
full conversation history traversal.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .selectors import ChatGPTSelectors

log = logging.getLogger(__name__)


class ResponseState(StrEnum):
    """State of a ChatGPT response being read."""
    IDLE = "IDLE"                          # No active generation
    THINKING = "THINKING"                  # Model is reasoning (o1/o3/thinking models)
    STREAMING = "STREAMING"                # Response is being streamed
    GENERATING_IMAGE = "GENERATING_IMAGE"  # DALL-E image generation in progress
    COMPLETED = "COMPLETED"                # Response fully rendered
    RATE_LIMITED = "RATE_LIMITED"           # Hit rate/usage limit
    REFUSED = "REFUSED"                    # Content policy refusal
    ERROR = "ERROR"                        # Error occurred


@dataclass
class CodeBlock:
    """Extracted code block from a ChatGPT response."""
    language: str
    code: str
    index: int  # Position in the response (0-based)


@dataclass
class ResponseMessage:
    """A single parsed response message from ChatGPT."""
    role: str                           # "assistant" or "user"
    text: str                           # Full text content (markdown)
    plain_text: str                     # Text without markdown formatting
    code_blocks: list[CodeBlock]        # Extracted code blocks
    has_image: bool                     # Whether the response contains an image
    is_thinking: bool                   # Whether this includes a thinking/reasoning block
    thinking_content: str               # Content of the thinking block if present
    timestamp: float                    # When this message was captured
    turn_index: int                     # Conversation turn number (0-based)

    @property
    def word_count(self) -> int:
        return len(self.plain_text.split())


@dataclass
class ConversationSnapshot:
    """Complete snapshot of a ChatGPT conversation."""
    messages: list[ResponseMessage] = field(default_factory=list)
    title: str = ""
    model: str = ""
    url: str = ""
    captured_at: float = 0.0

    @property
    def turn_count(self) -> int:
        return len(self.messages)

    @property
    def assistant_messages(self) -> list[ResponseMessage]:
        return [m for m in self.messages if m.role == "assistant"]

    @property
    def user_messages(self) -> list[ResponseMessage]:
        return [m for m in self.messages if m.role == "user"]

    @property
    def latest_response(self) -> ResponseMessage | None:
        assistant = self.assistant_messages
        return assistant[-1] if assistant else None


class ResponseReader:
    """
    Production-grade ChatGPT response reader.

    Features:
    - Real-time streaming detection (watches DOM changes)
    - Completion verification (detects when generation is fully done)
    - Markdown-aware text extraction
    - Code block parsing with language detection
    - Thinking/reasoning block extraction
    - Image detection within responses
    - Rate limit and content policy refusal detection
    - Full conversation history traversal
    - Heartbeat callbacks for long-running operations
    """

    def __init__(self, page: Any, selectors: ChatGPTSelectors):
        self.page = page
        self.selectors = selectors
        self.log = logging.getLogger("chatgpt.engine.response_reader")
        self._last_text_length = 0
        self._stable_count = 0

    # ═══════════════════════════════════════════════════════════════════════
    # Response State Detection
    # ═══════════════════════════════════════════════════════════════════════

    def detect_state(self) -> ResponseState:
        """Detects the current state of ChatGPT's response generation."""
        try:
            # Check for active thinking indicator
            thinking = self.selectors.thinking_indicator(self.page)
            if thinking:
                return ResponseState.THINKING

            # Check for active generation (Stop button visible)
            stop = self.selectors.stop_button(self.page)
            if stop:
                return ResponseState.STREAMING

            # Check for rate limit in visible alerts or banners
            error_el = self.page.locator('[role="alert"], div[class*="error"], div[class*="banner"]')
            if error_el.count() > 0:
                err_text = error_el.first.inner_text().lower()
                rate_limit_triggers = [
                    "you've reached your limit", "usage cap", "too many requests", "limit resets in"
                ]
                if any(trigger in err_text for trigger in rate_limit_triggers):
                    return ResponseState.RATE_LIMITED

            # Check for error state
            error = self.selectors.error_banner(self.page)
            if error:
                return ResponseState.ERROR

            # Check if there's a regenerate button (means generation completed)
            regen = self.selectors.regenerate_button(self.page)
            if regen:
                return ResponseState.COMPLETED

            return ResponseState.IDLE

        except Exception as exc:  # noqa: BLE001
            self.log.debug("RESPONSE_STATE_DETECTION_ERROR error=%r", exc)
            return ResponseState.IDLE

    # ═══════════════════════════════════════════════════════════════════════
    # Wait for Complete Response
    # ═══════════════════════════════════════════════════════════════════════

    def wait_for_response(
        self,
        timeout_seconds: float = 300.0,
        heartbeat: Callable[[], None] | None = None,
        poll_interval: float = 1.0,
        stable_threshold: int = 5,
    ) -> ResponseMessage:
        """
        Waits for ChatGPT to finish generating a response and returns the complete text.

        Uses a multi-signal completion detection strategy:
        1. Stop button disappears (primary signal)
        2. Regenerate button appears (confirmation signal)
        3. Text stabilization (DOM text unchanged for N polls — fallback signal)
        4. Thinking indicator transitions

        Args:
            timeout_seconds: Maximum wait time
            heartbeat: Optional callback invoked each poll cycle (for lease renewal)
            poll_interval: Seconds between DOM polls
            stable_threshold: Number of consecutive stable polls to consider generation complete

        Returns:
            The complete ResponseMessage

        Raises:
            TimeoutError: If response doesn't complete within timeout
            RuntimeError: If rate limited or content refused
        """
        deadline = time.monotonic() + timeout_seconds
        self._last_text_length = 0
        self._stable_count = 0
        was_streaming = False

        self.log.info("WAITING_FOR_RESPONSE timeout=%.0fs", timeout_seconds)

        while time.monotonic() < deadline:
            if heartbeat:
                heartbeat()

            state = self.detect_state()

            if state == ResponseState.RATE_LIMITED:
                raise RuntimeError("ChatGPT rate limit reached")
            if state == ResponseState.REFUSED:
                self.log.warning("RESPONSE_REFUSED — reading refusal text")
                return self._read_latest_assistant_message()
            if state == ResponseState.ERROR:
                error_text = self._read_error_text()
                raise RuntimeError(f"ChatGPT error: {error_text}")

            if state in {ResponseState.STREAMING, ResponseState.THINKING}:
                was_streaming = True
                self._stable_count = 0

            # ── Modern ChatGPT completion signal: [data-message-complete] ──
            try:
                if was_streaming:
                    complete_msgs = self.page.locator('[data-message-complete="true"]')
                    if complete_msgs.count() > 0:
                        stop_btn = self.selectors.stop_button(self.page)
                        if not stop_btn:
                            self.log.info("RESPONSE_COMPLETED signal=data_message_complete")
                            time.sleep(0.4)
                            msg = self._read_latest_assistant_message()
                            if msg.text:
                                return msg
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)

            if state == ResponseState.COMPLETED and was_streaming:
                self.log.info("RESPONSE_COMPLETED signal=stop_button_disappeared")
                time.sleep(0.4)
                return self._read_latest_assistant_message()

            # ── Resilient text stability check (handles fast responses) ──────
            current_text = self._read_raw_text()
            if len(current_text) > 0 and len(current_text) == self._last_text_length:
                self._stable_count += 1
                stop_btn = self.selectors.stop_button(self.page)
                if not stop_btn and self._stable_count >= min(stable_threshold, 3):
                    self.log.info("RESPONSE_COMPLETED signal=text_stability count=%d", self._stable_count)
                    return self._read_latest_assistant_message()
            else:
                self._stable_count = 0
                self._last_text_length = len(current_text)

            time.sleep(poll_interval)

        raise TimeoutError(f"Response not completed within {timeout_seconds}s")

    def stream_response(
        self,
        timeout_seconds: float = 300.0,
        heartbeat: Callable[[], None] | None = None,
        poll_interval: float = 0.5,
    ) -> Generator[str, None, ResponseMessage]:
        """
        Streams ChatGPT response text in real-time as it's being generated.

        Yields incremental text chunks as they appear.
        Returns the final complete ResponseMessage when generation completes.

        Usage:
            streamer = reader.stream_response()
            for chunk in streamer:
                print(chunk, end="", flush=True)
            final_message = streamer.value  # After StopIteration
        """
        deadline = time.monotonic() + timeout_seconds
        last_text = ""
        was_streaming = False
        stable_count = 0

        while time.monotonic() < deadline:
            if heartbeat:
                heartbeat()

            state = self.detect_state()

            if state == ResponseState.RATE_LIMITED:
                raise RuntimeError("ChatGPT rate limit reached")

            if state in {ResponseState.STREAMING, ResponseState.THINKING}:
                was_streaming = True

            current_text = self._read_raw_text()

            # Yield new text chunks
            if len(current_text) > len(last_text):
                new_chunk = current_text[len(last_text):]
                yield new_chunk
                last_text = current_text
                stable_count = 0
            else:
                stable_count += 1

            if was_streaming and state == ResponseState.COMPLETED:
                # Yield any final text
                current_text = self._read_raw_text()
                if len(current_text) > len(last_text):
                    yield current_text[len(last_text):]
                return self._read_latest_assistant_message()

            if was_streaming and stable_count >= 10:
                return self._read_latest_assistant_message()

            time.sleep(poll_interval)

        raise TimeoutError(f"Streaming not completed within {timeout_seconds}s")

    # ═══════════════════════════════════════════════════════════════════════
    # Conversation History
    # ═══════════════════════════════════════════════════════════════════════

    def read_conversation(self) -> ConversationSnapshot:
        """
        Reads the entire current conversation from the page DOM.

        Returns a ConversationSnapshot with all user and assistant messages,
        code blocks, images, and metadata.
        """
        snapshot = ConversationSnapshot(captured_at=time.time())

        # Read URL
        try:
            snapshot.url = self.page.url
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        # Read current model (from model switcher text)
        try:
            switcher = self.selectors.model_switcher(self.page)
            if switcher:
                snapshot.model = switcher.locator.inner_text().strip()
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        # Read title from page
        try:
            snapshot.title = self.page.title().replace(" | ChatGPT", "").replace("ChatGPT", "").strip()
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        # Read all conversation turns
        turn_index = 0
        try:
            # Try to get all conversation turns in order
            turns = self.page.locator('[data-testid^="conversation-turn-"]')
            count = turns.count()

            if count == 0:
                # Fallback: try article-based extraction
                turns = self.page.locator("main article")
                count = turns.count()

            for i in range(count):
                turn = turns.nth(i)
                try:
                    role = self._detect_role(turn)
                    text = self._extract_text(turn)
                    plain = self._strip_markdown(text)
                    codes = self._extract_code_blocks(turn)
                    has_img = self._has_image(turn)
                    is_thinking, thinking_text = self._extract_thinking(turn)

                    msg = ResponseMessage(
                        role=role,
                        text=text,
                        plain_text=plain,
                        code_blocks=codes,
                        has_image=has_img,
                        is_thinking=is_thinking,
                        thinking_content=thinking_text,
                        timestamp=time.time(),
                        turn_index=turn_index,
                    )
                    snapshot.messages.append(msg)
                    turn_index += 1
                except Exception as exc:  # noqa: BLE001
                    self.log.debug("TURN_PARSE_ERROR index=%d error=%r", i, exc)
                    continue

        except Exception as exc:  # noqa: BLE001
            self.log.warning("CONVERSATION_READ_ERROR error=%r", exc)

        return snapshot

    def read_last_n_messages(self, n: int = 1) -> list[ResponseMessage]:
        """Reads the last N messages from the conversation."""
        conversation = self.read_conversation()
        return conversation.messages[-n:] if conversation.messages else []

    # ═══════════════════════════════════════════════════════════════════════
    # Internal Extraction Methods
    # ═══════════════════════════════════════════════════════════════════════

    def _read_latest_assistant_message(self) -> ResponseMessage:
        """Reads and parses the most recent assistant message from the DOM."""
        try:
            # Try to find the last assistant turn using modern and classic selectors
            turns = self.page.locator(
                '[data-message-role="assistant"], [data-message-author-role="assistant"], [data-assistant-markdown], div:has(h4:has-text("ChatGPT said:")), h4:has-text("ChatGPT said:") ~ div'
            )
            count = turns.count()
            if count == 0:
                turns = self.page.locator("main article, main div.markdown, [data-conversation-transcript] li:last-child")
                count = turns.count()

            if count == 0:
                return ResponseMessage(
                    role="assistant", text="", plain_text="",
                    code_blocks=[], has_image=False, is_thinking=False,
                    thinking_content="", timestamp=time.time(), turn_index=0,
                )

            last_turn = turns.nth(count - 1)
            from core.dom_markdown import extract_dom_markdown
            dom_text = extract_dom_markdown(last_turn)
            text = dom_text if dom_text else self._extract_text(last_turn)
            plain = self._strip_markdown(text)
            codes = self._extract_code_blocks(last_turn)
            has_img = self._has_image(last_turn)
            is_thinking, thinking_text = self._extract_thinking(last_turn)

            return ResponseMessage(
                role="assistant",
                text=text,
                plain_text=plain,
                code_blocks=codes,
                has_image=has_img,
                is_thinking=is_thinking,
                thinking_content=thinking_text,
                timestamp=time.time(),
                turn_index=count - 1,
            )
        except Exception as exc:  # noqa: BLE001
            self.log.warning("LATEST_MESSAGE_READ_ERROR error=%r", exc)
            return ResponseMessage(
                role="assistant", text="", plain_text="",
                code_blocks=[], has_image=False, is_thinking=False,
                thinking_content="", timestamp=time.time(), turn_index=0,
            )

    def _read_raw_text(self) -> str:
        """Reads the raw text content from the latest assistant message (fast, no parsing)."""
        try:
            # Target the markdown prose container in the last assistant message
            for _, selector in self.selectors.response_text_candidates:
                locator = self.page.locator(selector)
                count = locator.count()
                if count > 0:
                    return locator.nth(count - 1).inner_text().strip()
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
        return ""

    def _read_error_text(self) -> str:
        """Reads error banner text if present."""
        try:
            error = self.selectors.error_banner(self.page)
            if error:
                return error.locator.inner_text().strip()
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
        return "Unknown error"

    def _detect_role(self, turn_element: Any) -> str:
        """Detects whether a conversation turn is from the user or assistant."""
        try:
            # Check for role attribute
            for attr in ("data-message-role", "data-message-author-role"):
                role_el = turn_element.locator(f'[{attr}]').first
                if role_el.count() > 0:
                    role = role_el.get_attribute(attr)
                    if role:
                        return role
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        try:
            html = turn_element.inner_html()
            if 'data-message-role="user"' in html or 'data-message-author-role="user"' in html:
                return "user"
            if 'data-message-role="assistant"' in html or 'data-message-author-role="assistant"' in html or 'data-assistant-markdown' in html:
                return "assistant"
            if "markdown" in html.lower() and "prose" in html.lower():
                return "assistant"
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        return "assistant"  # Default assumption

    def _extract_text(self, turn_element: Any) -> str:
        """Extracts formatted text from a conversation turn element, preserving code blocks with markdown fences."""
        try:
            formatted = turn_element.evaluate(r"""el => {
                const target = el.hasAttribute('data-assistant-markdown') ? el : (el.querySelector('[data-assistant-markdown]') || el);
                const pres = target.querySelectorAll('pre');
                const originalHtmls = [];
                pres.forEach(pre => {
                    originalHtmls.push(pre.innerHTML);
                    const code = pre.querySelector('code');
                    let lang = '';
                    if (code && code.className) {
                        const m = code.className.match(/language-(\w+)/);
                        if (m) lang = m[1];
                    }
                    const codeText = (code ? code.innerText : pre.innerText).replace(/^\s*Copy code\s*/i, '').trim();
                    pre.innerText = `\n\n\`\`\`${lang}\n${codeText}\n\`\`\`\n\n`;
                });
                const text = target.innerText ? target.innerText.trim() : el.innerText.trim();
                pres.forEach((pre, i) => {
                    pre.innerHTML = originalHtmls[i];
                });
                return text;
            }""")
            if formatted:
                formatted = re.sub(r"^ChatGPT said:\s*", "", formatted, flags=re.IGNORECASE)
                formatted = re.sub(r"\bCopy code\b|\bCopy\b|\bEdit\b|\b\d+\s*/\s*\d+\b", "", formatted)
                return formatted.strip()
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        try:
            # Fallback to direct inner_text
            text = turn_element.inner_text().strip()
            text = re.sub(r"^ChatGPT said:\s*", "", text, flags=re.IGNORECASE)
            text = re.sub(r"\bCopy code\b|\bCopy\b|\bEdit\b|\b\d+\s*/\s*\d+\b", "", text)
            return text.strip()
        except Exception:  # noqa: BLE001
            return ""

    def _strip_markdown(self, text: str) -> str:
        """Strips markdown formatting to produce plain text."""
        plain = text
        # Remove code block markers
        plain = re.sub(r"```[\w]*\n?", "", plain)
        # Remove inline code
        plain = re.sub(r"`([^`]+)`", r"\1", plain)
        # Remove bold/italic
        plain = re.sub(r"\*{1,3}([^*]+)\*{1,3}", r"\1", plain)
        plain = re.sub(r"_{1,3}([^_]+)_{1,3}", r"\1", plain)
        # Remove headers
        plain = re.sub(r"^#{1,6}\s+", "", plain, flags=re.MULTILINE)
        # Remove links, keep text
        plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", plain)
        # Remove images
        plain = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", plain)
        # Remove horizontal rules
        plain = re.sub(r"^[-*_]{3,}\s*$", "", plain, flags=re.MULTILINE)
        # Clean up extra whitespace
        plain = re.sub(r"\n{3,}", "\n\n", plain)
        return plain.strip()

    def _extract_code_blocks(self, turn_element: Any) -> list[CodeBlock]:
        """Extracts all code blocks from a conversation turn."""
        blocks: list[CodeBlock] = []
        try:
            code_elements = turn_element.locator("pre code, .code-block__code code, pre")
            count = code_elements.count()
            for i in range(count):
                el = code_elements.nth(i)
                try:
                    code_text = el.inner_text().strip()
                    # Detect language from class
                    classes = el.get_attribute("class") or ""
                    lang = ""
                    lang_match = re.search(r"language-(\w+)", classes)
                    if lang_match:
                        lang = lang_match.group(1)
                    elif "hljs" in classes:
                        # Try parent pre element for language
                        parent_classes = turn_element.locator("pre").nth(i).get_attribute("class") or ""
                        lang_match = re.search(r"language-(\w+)", parent_classes)
                        if lang_match:
                            lang = lang_match.group(1)

                    blocks.append(CodeBlock(language=lang, code=code_text, index=i))
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Skipping item after error: %r", _exc)
                    continue
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
        return blocks

    def _has_image(self, turn_element: Any) -> bool:
        """Checks if a conversation turn contains a generated image."""
        try:
            imgs = turn_element.locator("img[src*='oaiusercontent.com'], img[src*='blob:'], img[alt*='Generated']")
            return imgs.count() > 0
        except Exception:  # noqa: BLE001
            return False

    def _extract_thinking(self, turn_element: Any) -> tuple[bool, str]:
        """Extracts thinking/reasoning content from a turn (o1/o3 models)."""
        try:
            # Check for thinking toggle/details
            thinking_el = turn_element.locator(
                'details:has(summary:has-text("Thought")), '
                '[data-testid*="thought"], '
                'button:has-text("Thinking") + div, '
                '.thought-content'
            )
            if thinking_el.count() > 0:
                text = thinking_el.first.inner_text().strip()
                # Remove the "Thought for X seconds" prefix
                text = re.sub(r"^Thought\s+for\s+\d+\s+seconds?\s*", "", text).strip()
                return True, text
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
        return False, ""
