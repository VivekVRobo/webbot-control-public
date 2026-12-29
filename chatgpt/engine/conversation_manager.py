"""
ChatGPT Full-Capability Engine — Production Conversation Manager

Manages multi-turn conversations, conversation history navigation,
chat creation/deletion/renaming, and conversation export.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from .selectors import ChatGPTSelectors, SelectorNotFound

log = logging.getLogger(__name__)


class ConversationAction(StrEnum):
    CREATE = "CREATE"
    NAVIGATE = "NAVIGATE"
    RENAME = "RENAME"
    DELETE = "DELETE"
    ARCHIVE = "ARCHIVE"
    PIN = "PIN"


@dataclass
class ConversationInfo:
    """Metadata for a single conversation in the sidebar."""
    title: str
    url: str = ""
    conversation_id: str = ""
    is_current: bool = False
    index: int = 0


@dataclass
class ConversationActionResult:
    """Result of a conversation management action."""
    success: bool
    action: ConversationAction
    conversation_id: str = ""
    title: str = ""
    error: str = ""


@dataclass
class ExportedConversation:
    """A fully exported conversation with all messages."""
    title: str
    model: str
    url: str
    messages: list[dict[str, Any]]
    exported_at: float
    total_turns: int


class ConversationManager:
    """
    Production-grade ChatGPT conversation manager.

    Features:
    - Create new conversations with optional model selection
    - Navigate between existing conversations in sidebar
    - List all visible conversations with titles
    - Rename conversations
    - Delete conversations with confirmation
    - Export conversations to JSON
    - Multi-turn conversation orchestration
    - Sidebar open/close management
    - Conversation search
    """

    def __init__(self, page: Any, selectors: ChatGPTSelectors):
        self.page = page
        self.selectors = selectors
        self.log = logging.getLogger("chatgpt.engine.conversation_manager")

    # ═══════════════════════════════════════════════════════════════════════
    # Create & Navigate
    # ═══════════════════════════════════════════════════════════════════════

    def new_conversation(self) -> ConversationActionResult:
        """Creates a new chat conversation."""
        try:
            # Try the New Chat button first
            try:
                new_chat = self.selectors.new_chat(self.page)
                new_chat.locator.click(timeout=3000)
            except SelectorNotFound:
                # Fallback: navigate to root URL
                self.page.goto("https://chatgpt.com/", wait_until="domcontentloaded", timeout=30000)

            time.sleep(2.0)

            # Verify we're on a fresh chat (composer visible, no messages)
            try:
                self.selectors.composer(self.page)
            except SelectorNotFound:
                time.sleep(3.0)
                self.selectors.composer(self.page)

            url = self.page.url
            conv_id = self._extract_conversation_id(url)

            self.log.info("NEW_CONVERSATION_CREATED url='%s'", url)
            return ConversationActionResult(
                success=True, action=ConversationAction.CREATE,
                conversation_id=conv_id, title="New chat",
            )

        except Exception as exc:  # noqa: BLE001
            self.log.error("NEW_CONVERSATION_FAILED error=%r", exc)
            return ConversationActionResult(
                success=False, action=ConversationAction.CREATE,
                error=str(exc),
            )

    def navigate_to_conversation(self, identifier: str) -> ConversationActionResult:
        """
        Navigates to a specific conversation.

        Args:
            identifier: Conversation ID, URL, or title substring to match
        """
        try:
            # If it's a URL, navigate directly
            if identifier.startswith("http"):
                self.page.goto(identifier, wait_until="domcontentloaded", timeout=30000)
                time.sleep(2.0)
                return ConversationActionResult(
                    success=True, action=ConversationAction.NAVIGATE,
                    conversation_id=self._extract_conversation_id(identifier),
                )

            # If it's a conversation ID (UUID-like), navigate by URL
            if re.match(r"^[a-f0-9-]{36}$", identifier):
                url = f"https://chatgpt.com/c/{identifier}"
                self.page.goto(url, wait_until="domcontentloaded", timeout=30000)
                time.sleep(2.0)
                return ConversationActionResult(
                    success=True, action=ConversationAction.NAVIGATE,
                    conversation_id=identifier,
                )

            # Otherwise, search by title in sidebar
            self._ensure_sidebar_open()
            conversations = self.list_conversations()
            for conv in conversations:
                if identifier.lower() in conv.title.lower():
                    return self._click_conversation(conv)

            return ConversationActionResult(
                success=False, action=ConversationAction.NAVIGATE,
                error=f"Conversation not found: {identifier}",
            )

        except Exception as exc:  # noqa: BLE001
            self.log.error("NAVIGATE_FAILED error=%r", exc)
            return ConversationActionResult(
                success=False, action=ConversationAction.NAVIGATE,
                error=str(exc),
            )

    # ═══════════════════════════════════════════════════════════════════════
    # List & Search
    # ═══════════════════════════════════════════════════════════════════════

    def list_conversations(self, max_count: int = 50) -> list[ConversationInfo]:
        """Lists all visible conversations from the sidebar."""
        conversations: list[ConversationInfo] = []

        try:
            self._ensure_sidebar_open()
            time.sleep(0.5)

            # Try to find conversation links in sidebar
            links = self.page.locator('nav a[href*="/c/"]')
            count = min(links.count(), max_count)

            current_url = self.page.url

            for i in range(count):
                try:
                    link = links.nth(i)
                    href = link.get_attribute("href") or ""
                    title = link.inner_text().strip()
                    conv_id = self._extract_conversation_id(href)
                    is_current = conv_id in current_url if conv_id else False

                    conversations.append(ConversationInfo(
                        title=title,
                        url=f"https://chatgpt.com{href}" if href.startswith("/") else href,
                        conversation_id=conv_id,
                        is_current=is_current,
                        index=i,
                    ))
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Skipping item after error: %r", _exc)
                    continue

        except Exception as exc:  # noqa: BLE001
            self.log.warning("LIST_CONVERSATIONS_ERROR error=%r", exc)

        return conversations

    def search_conversation(self, query: str) -> list[ConversationInfo]:
        """
        Searches conversations by title.
        Performs a local filter on the visible sidebar list.
        """
        all_convs = self.list_conversations(max_count=100)
        query_lower = query.lower()
        return [c for c in all_convs if query_lower in c.title.lower()]

    def get_current_conversation(self) -> ConversationInfo:
        """Returns info about the currently active conversation."""
        try:
            url = self.page.url
            conv_id = self._extract_conversation_id(url)
            title = self.page.title().replace(" | ChatGPT", "").replace("ChatGPT", "").strip()
            return ConversationInfo(
                title=title or "New chat",
                url=url,
                conversation_id=conv_id,
                is_current=True,
            )
        except Exception:  # noqa: BLE001
            return ConversationInfo(title="Unknown", is_current=True)

    # ═══════════════════════════════════════════════════════════════════════
    # Rename & Delete
    # ═══════════════════════════════════════════════════════════════════════

    def rename_conversation(self, conversation_id: str, new_title: str) -> ConversationActionResult:
        """
        Renames a conversation.

        This right-clicks the conversation in the sidebar to open
        the context menu and selects "Rename".
        """
        try:
            self._ensure_sidebar_open()

            # Find the conversation link
            link = self.page.locator(f'nav a[href*="{conversation_id}"]').first
            if not link.is_visible():
                return ConversationActionResult(
                    success=False, action=ConversationAction.RENAME,
                    error=f"Conversation not found in sidebar: {conversation_id}",
                )

            # Right-click or hover to reveal options
            link.hover()
            time.sleep(0.5)

            # Look for the three-dot menu button that appears on hover
            menu_btn = link.locator('button, [data-testid*="options"]').first
            try:
                if menu_btn.is_visible():
                    menu_btn.click()
                    time.sleep(0.5)
            except Exception:  # noqa: BLE001
                # Try right-click as fallback
                link.click(button="right")
                time.sleep(0.5)

            # Click "Rename" in the context menu
            rename_option = self.page.locator(
                '[role="menuitem"]:has-text("Rename"), '
                'button:has-text("Rename"), '
                'div:has-text("Rename")'
            ).first
            rename_option.click()
            time.sleep(0.5)

            # Clear existing title and type new one
            active_input = self.page.locator('input:focus, [contenteditable="true"]:focus').first
            active_input.fill(new_title)
            active_input.press("Enter")
            time.sleep(1.0)

            self.log.info("CONVERSATION_RENAMED id='%s' title='%s'", conversation_id, new_title)
            return ConversationActionResult(
                success=True, action=ConversationAction.RENAME,
                conversation_id=conversation_id, title=new_title,
            )

        except Exception as exc:  # noqa: BLE001
            self.log.error("RENAME_FAILED error=%r", exc)
            try:
                self.page.keyboard.press("Escape")
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)
            return ConversationActionResult(
                success=False, action=ConversationAction.RENAME,
                conversation_id=conversation_id, error=str(exc),
            )

    def delete_conversation(self, conversation_id: str) -> ConversationActionResult:
        """
        Deletes a conversation with confirmation.

        Opens the context menu and clicks Delete, then confirms.
        """
        try:
            self._ensure_sidebar_open()

            link = self.page.locator(f'nav a[href*="{conversation_id}"]').first
            if not link.is_visible():
                return ConversationActionResult(
                    success=False, action=ConversationAction.DELETE,
                    error=f"Conversation not found: {conversation_id}",
                )

            # Hover to reveal options
            link.hover()
            time.sleep(0.5)

            menu_btn = link.locator('button, [data-testid*="options"]').first
            try:
                if menu_btn.is_visible():
                    menu_btn.click()
                    time.sleep(0.5)
            except Exception:  # noqa: BLE001
                link.click(button="right")
                time.sleep(0.5)

            # Click Delete
            delete_option = self.page.locator(
                '[role="menuitem"]:has-text("Delete"), '
                'button:has-text("Delete")'
            ).first
            delete_option.click()
            time.sleep(0.5)

            # Confirm deletion
            confirm_btn = self.page.locator(
                'button:has-text("Delete"), '
                'button:has-text("Confirm"), '
                '[data-testid*="confirm"]'
            ).last
            confirm_btn.click()
            time.sleep(1.0)

            self.log.info("CONVERSATION_DELETED id='%s'", conversation_id)
            return ConversationActionResult(
                success=True, action=ConversationAction.DELETE,
                conversation_id=conversation_id,
            )

        except Exception as exc:  # noqa: BLE001
            self.log.error("DELETE_FAILED error=%r", exc)
            try:
                self.page.keyboard.press("Escape")
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)
            return ConversationActionResult(
                success=False, action=ConversationAction.DELETE,
                conversation_id=conversation_id, error=str(exc),
            )

    # ═══════════════════════════════════════════════════════════════════════
    # Export
    # ═══════════════════════════════════════════════════════════════════════

    def export_conversation(self, output_path: str | Path | None = None) -> ExportedConversation:
        """
        Exports the current conversation to a structured format.

        Reads all turns from the DOM and produces a clean JSON representation.
        """
        from .response_reader import ResponseReader

        reader = ResponseReader(self.page, self.selectors)
        snapshot = reader.read_conversation()

        messages = []
        for msg in snapshot.messages:
            entry: dict[str, Any] = {
                "role": msg.role,
                "text": msg.text,
                "turn_index": msg.turn_index,
            }
            if msg.code_blocks:
                entry["code_blocks"] = [
                    {"language": cb.language, "code": cb.code, "index": cb.index}
                    for cb in msg.code_blocks
                ]
            if msg.has_image:
                entry["has_image"] = True
            if msg.is_thinking:
                entry["thinking_content"] = msg.thinking_content
            messages.append(entry)

        exported = ExportedConversation(
            title=snapshot.title,
            model=snapshot.model,
            url=snapshot.url,
            messages=messages,
            exported_at=time.time(),
            total_turns=snapshot.turn_count,
        )

        if output_path:
            path = Path(output_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps({
                    "title": exported.title,
                    "model": exported.model,
                    "url": exported.url,
                    "messages": exported.messages,
                    "exported_at": exported.exported_at,
                    "total_turns": exported.total_turns,
                }, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            self.log.info("CONVERSATION_EXPORTED path='%s' turns=%d", path, exported.total_turns)

        return exported

    # ═══════════════════════════════════════════════════════════════════════
    # Multi-Turn Orchestration
    # ═══════════════════════════════════════════════════════════════════════

    def send_and_wait(
        self,
        message: str,
        timeout_seconds: float = 300.0,
        model: str | None = None,
    ) -> dict[str, Any]:
        """
        High-level: Send a message and wait for the complete response.

        Optionally switches model before sending. Returns a dict with
        the response text, code blocks, and metadata.

        This is the primary API for single-turn interactions.
        """
        from .response_reader import ResponseReader

        # Switch model if requested
        if model:
            from .model_switcher import ModelSwitcher
            switcher = ModelSwitcher(self.page, self.selectors)
            switch_result = switcher.switch_model(model)
            if not switch_result.success:
                self.log.warning("MODEL_SWITCH_FAILED target='%s' error='%s'",
                                 model, switch_result.error)

        # Type and send the message
        self._send_message(message)

        # Wait for response
        reader = ResponseReader(self.page, self.selectors)
        response = reader.wait_for_response(timeout_seconds=timeout_seconds)

        return {
            "role": response.role,
            "text": response.text,
            "plain_text": response.plain_text,
            "code_blocks": [
                {"language": cb.language, "code": cb.code}
                for cb in response.code_blocks
            ],
            "has_image": response.has_image,
            "is_thinking": response.is_thinking,
            "thinking_content": response.thinking_content,
            "word_count": response.word_count,
        }

    def multi_turn(
        self,
        messages: Sequence[str],
        timeout_per_turn: float = 300.0,
        inter_turn_delay: float = 3.0,
        model: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Executes a multi-turn conversation.

        Sends each message in sequence, waiting for the response before
        sending the next one.

        Returns list of response dicts (one per turn).
        """
        responses: list[dict[str, Any]] = []

        for i, msg in enumerate(messages):
            self.log.info("MULTI_TURN turn=%d/%d", i + 1, len(messages))

            # Only switch model on first turn
            turn_model = model if i == 0 else None
            response = self.send_and_wait(msg, timeout_per_turn, turn_model)
            responses.append(response)

            if i < len(messages) - 1:
                time.sleep(inter_turn_delay)

        return responses

    # ═══════════════════════════════════════════════════════════════════════
    # Internal Helpers
    # ═══════════════════════════════════════════════════════════════════════

    def _send_message(self, message: str) -> None:
        """Types a message into the composer and sends it."""
        # Wait for composer
        try:
            self.page.wait_for_selector(
                "#prompt-textarea, [data-testid='prompt-textarea'], div[contenteditable='true'], textarea",
                timeout=15000,
            )
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        composer = self.selectors.composer(self.page)
        composer.locator.click()
        time.sleep(0.5)

        # In modern ChatGPT, clicking might focus or mount #prompt-textarea or ProseMirror
        active_editor = None
        for sel in ('#prompt-textarea', '[data-testid="prompt-textarea"]', 'div[contenteditable="true"]', 'textarea', '[role="textbox"]'):
            loc = self.page.locator(sel).first
            try:
                if loc.count() > 0 and loc.is_visible():
                    active_editor = loc
                    break
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        if not active_editor:
            active_editor = composer.locator

        # Fill the prompt
        filled = False
        try:
            active_editor.fill(message, timeout=3000)
            filled = True
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        if not filled:
            try:
                active_editor.click(timeout=2000)
                self.page.keyboard.press("Control+A")
                self.page.keyboard.press("Backspace")
                self.page.keyboard.insert_text(message)
                filled = True
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)

        if not filled:
            try:
                active_editor.press_sequentially(message, delay=5)
            except Exception:  # noqa: BLE001
                self.page.keyboard.insert_text(message)

        # Wait for React to stabilize
        time.sleep(1.0)

        # Send
        dispatched = False
        try:
            send = self.selectors.send_button(self.page)
            if send.locator.is_enabled():
                send.locator.click(timeout=3000)
                dispatched = True
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        if not dispatched:
            try:
                active_editor.press("Enter")
            except Exception:  # noqa: BLE001
                self.page.keyboard.press("Enter")

        time.sleep(0.5)

    def _ensure_sidebar_open(self) -> None:
        """Opens the sidebar if it's collapsed."""
        try:
            # Check if sidebar is visible by looking for conversation links
            links = self.page.locator('nav a[href*="/c/"]')
            if links.count() > 0:
                return  # Already visible

            # Try toggling sidebar
            toggle = self.selectors.sidebar_toggle(self.page)
            if toggle:
                toggle.locator.click()
                time.sleep(1.0)
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

    def _click_conversation(self, conv: ConversationInfo) -> ConversationActionResult:
        """Clicks a conversation link in the sidebar."""
        try:
            if conv.conversation_id:
                link = self.page.locator(f'nav a[href*="{conv.conversation_id}"]').first
            else:
                link = self.page.locator(f'nav a:has-text("{conv.title}")').first

            link.click(timeout=3000)
            time.sleep(2.0)

            return ConversationActionResult(
                success=True, action=ConversationAction.NAVIGATE,
                conversation_id=conv.conversation_id, title=conv.title,
            )
        except Exception as exc:  # noqa: BLE001
            return ConversationActionResult(
                success=False, action=ConversationAction.NAVIGATE,
                conversation_id=conv.conversation_id, error=str(exc),
            )

    @staticmethod
    def _extract_conversation_id(url_or_href: str) -> str:
        """Extracts conversation UUID from a URL or href."""
        match = re.search(r"/c/([a-f0-9-]+)", url_or_href)
        return match.group(1) if match else ""
