"""
ChatGPT Full-Capability Engine — Unified Controller

The master API that provides human-like control over every ChatGPT capability.
This is the single entry point that ties together all engine modules.

Usage:
    from chatgpt.engine.controller import ChatGPTController

    ctrl = ChatGPTController()
    ctrl.start()
    ctrl.login()

    # Text conversation
    response = ctrl.send("Explain quantum computing in simple terms")
    print(response["text"])

    # Multi-turn
    responses = ctrl.multi_turn([
        "Write a Python function to sort a list",
        "Now add type hints",
        "Add unit tests for it",
    ])

    # Model switching
    ctrl.switch_model("o1")

    # File upload + analysis
    ctrl.upload_file("data.csv")
    response = ctrl.send("Analyze this data and show trends")

    # Image generation
    response = ctrl.send("Generate an image of a sunset over mountains")

    # Code Interpreter
    response = ctrl.send("Write and run Python code to calculate fibonacci(100)")
    code_result = ctrl.wait_for_code_execution()

    # Conversation management
    conversations = ctrl.list_conversations()
    ctrl.new_conversation()
    ctrl.export_conversation("output.json")

    ctrl.close()
"""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

try:
    from ..config import EngineConfig
except (ImportError, ValueError):
    try:
        from chatgpt.config import EngineConfig
    except ImportError:
        from chatgpt.config import EngineConfig

from .browser import BrowserController
from .conversation_manager import ConversationInfo, ConversationManager, ExportedConversation
from .file_upload import BatchUploadResult, FileUploadManager, UploadResult
from .model_switcher import ModelCapabilities, ModelFamily, ModelSwitcher, SwitchResult
from .response_reader import (
    ConversationSnapshot,
    ResponseMessage,
    ResponseReader,
    ResponseState,
)
from .selectors import ChatGPTSelectors, SelectorNotFound
from .session import SessionManager
from .tool_controller import (
    CodeExecutionResult,
    ToolController,
    ToolType,
    WebBrowsingResult,
)


@dataclass
class ImageGenResult:
    """Result of a ChatGPT image generation request."""
    success: bool
    saved_path: Path | None = None
    response_text: str = ""
    error: str = ""


@dataclass
class ControllerStatus:
    """Status snapshot of the controller."""
    is_running: bool = False
    is_authenticated: bool = False
    current_model: str = ""
    current_conversation: str = ""
    current_url: str = ""
    response_state: str = ""
    active_tools: list[str] = field(default_factory=list)
    images_in_chat: int = 0
    messages_in_chat: int = 0


class ChatGPTController:
    """
    Unified production-grade ChatGPT browser automation controller.

    Provides a clean, high-level API for ALL ChatGPT capabilities:

    Core Chat:
        send(message) → response
        multi_turn(messages) → responses
        stream(message) → Generator[str]
        read_response() → ResponseMessage
        read_conversation() → ConversationSnapshot

    Model Control:
        switch_model(name) → SwitchResult
        get_model() → str
        list_models() → list[str]
        get_capabilities() → ModelCapabilities

    File Operations:
        upload_file(path) → UploadResult
        upload_files(paths) → BatchUploadResult
        upload_image(path, prompt) → UploadResult

    Conversation Management:
        new_conversation() → result
        list_conversations() → list[ConversationInfo]
        navigate_to(id_or_title) → result
        rename_conversation(id, title) → result
        delete_conversation(id) → result
        export_conversation(path) → ExportedConversation

    Tool Monitoring:
        wait_for_code_execution() → CodeExecutionResult
        download_code_output(dir) → list[Path]
        get_web_browsing_results() → WebBrowsingResult
        read_canvas() → str

    Browser Lifecycle:
        start() → page
        login() → None
        close() → None
        restart() → page
        status() → ControllerStatus
    """

    def __init__(self, config: EngineConfig | None = None, worker_id: str | None = None):
        try:
            from ..config import default_config
        except (ImportError, ValueError):
            try:
                from chatgpt.config import default_config
            except ImportError:
                from chatgpt.config import default_config
        self.config = config or default_config()
        self.worker_id = worker_id
        self.log = logging.getLogger("chatgpt.engine.controller")

        # Sub-controllers (initialized on start())
        self._browser: BrowserController | None = None
        self._selectors = ChatGPTSelectors()
        self._session: SessionManager | None = None
        self._reader: ResponseReader | None = None
        self._model_switcher: ModelSwitcher | None = None
        self._file_upload: FileUploadManager | None = None
        self._conversation: ConversationManager | None = None
        self._tools: ToolController | None = None
        self._page: Any = None

        self._messages_in_chat = 0
        self._is_running = False

    # ═══════════════════════════════════════════════════════════════════════
    # Lifecycle
    # ═══════════════════════════════════════════════════════════════════════

    def start(self, shared: bool = False) -> Any:
        """
        Launches Chrome and initializes all sub-controllers.

        Args:
            shared: If True, connects to existing Chrome via CDP (worker 2+)

        Returns:
            Playwright Page object
        """
        self.config.ensure_runtime_dirs()
        self._browser = BrowserController(self.config, worker_id=self.worker_id)

        if shared:
            self._page = self._browser.start_shared()
        else:
            self._page = self._browser.start()

        # Initialize sub-controllers
        self._session = SessionManager(self._selectors)
        self._reader = ResponseReader(self._page, self._selectors)
        self._model_switcher = ModelSwitcher(self._page, self._selectors)
        self._file_upload = FileUploadManager(self._page, self._selectors)
        self._conversation = ConversationManager(self._page, self._selectors)
        self._tools = ToolController(self._page, self._selectors)
        self._is_running = True

        # Ensure page navigates to ChatGPT if on blank page
        if self._page.url == "about:blank" or not self._page.url.startswith("https://chatgpt.com"):
            self._session.open_chatgpt(self._page)

        self.log.info("CONTROLLER_STARTED shared=%s url=%s", shared, self._page.url)
        return self._page

    @property
    def session(self) -> SessionManager:
        """Returns the SessionManager instance."""
        if not self._session:
            raise RuntimeError("Controller not started")
        return self._session

    def login(self, manual: bool = True) -> None:
        """
        Ensures ChatGPT session is authenticated.

        If not logged in and manual=True, opens ChatGPT and waits for
        the user to complete login in the browser window.
        """
        if not self._session or not self._page:
            raise RuntimeError("Controller not started. Call start() first.")

        if manual:
            self._session.bootstrap_manual_login(self._page)
        else:
            self._session.open_chatgpt(self._page)
            self._session.require_authenticated(self._page)

        self.log.info("CONTROLLER_AUTHENTICATED")

    def close(self) -> None:
        """Closes the browser and cleans up all resources."""
        if self._browser:
            self._browser.close()
        self._page = None
        self._is_running = False
        self.log.info("CONTROLLER_CLOSED")

    def restart(self) -> Any:
        """Restarts the browser and re-initializes controllers."""
        self.close()
        return self.start()

    @property
    def page(self) -> Any:
        """Returns the current Playwright Page object."""
        if not self._page:
            raise RuntimeError("Controller not started")
        return self._page

    # ═══════════════════════════════════════════════════════════════════════
    # Core Chat
    # ═══════════════════════════════════════════════════════════════════════

    def send(
        self,
        message: str,
        timeout: float = 300.0,
        model: str | None = None,
    ) -> dict[str, Any]:
        """
        Send a message to ChatGPT and wait for the complete response.

        Args:
            message: The text message to send
            timeout: Maximum wait time for response
            model: Optional model to switch to before sending

        Returns:
            Dict with: text, plain_text, code_blocks, has_image, is_thinking, etc.
        """
        assert self._conversation, "Controller not started"
        result = self._conversation.send_and_wait(message, timeout, model)
        self._messages_in_chat += 1
        return result

    def multi_turn(
        self,
        messages: Sequence[str],
        timeout_per_turn: float = 300.0,
        delay: float = 3.0,
        model: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Execute a multi-turn conversation.

        Sends each message in sequence, waiting for response between turns.
        """
        assert self._conversation, "Controller not started"
        results = self._conversation.multi_turn(messages, timeout_per_turn, delay, model)
        self._messages_in_chat += len(messages)
        return results

    def stream(
        self,
        message: str,
        timeout: float = 300.0,
    ):
        """
        Send a message and stream the response in real-time.

        Usage:
            for chunk in ctrl.stream("Tell me a story"):
                print(chunk, end="", flush=True)
        """
        assert self._conversation and self._reader, "Controller not started"
        self._conversation._send_message(message)
        self._messages_in_chat += 1
        return self._reader.stream_response(timeout_seconds=timeout)

    def read_response(self) -> ResponseMessage:
        """Reads the latest assistant response from the current page."""
        assert self._reader, "Controller not started"
        return self._reader._read_latest_assistant_message()

    def read_conversation(self) -> ConversationSnapshot:
        """Reads the entire current conversation."""
        assert self._reader, "Controller not started"
        return self._reader.read_conversation()

    def wait_for_response(self, timeout: float = 300.0) -> ResponseMessage:
        """Waits for the current response to complete (without sending a new message)."""
        assert self._reader, "Controller not started"
        return self._reader.wait_for_response(timeout_seconds=timeout)

    def response_state(self) -> ResponseState:
        """Returns the current response generation state."""
        assert self._reader, "Controller not started"
        return self._reader.detect_state()

    # ═══════════════════════════════════════════════════════════════════════
    # Model Control
    # ═══════════════════════════════════════════════════════════════════════

    def switch_model(self, model_name: str) -> SwitchResult:
        """Switches to the specified model."""
        assert self._model_switcher, "Controller not started"
        return self._model_switcher.switch_model(model_name)

    def get_model(self) -> str:
        """Returns the currently active model name."""
        assert self._model_switcher, "Controller not started"
        return self._model_switcher.detect_current_model()

    def get_model_family(self) -> ModelFamily:
        """Returns the ModelFamily enum for the current model."""
        assert self._model_switcher, "Controller not started"
        return self._model_switcher.detect_model_family()

    def list_models(self) -> list[str]:
        """Lists all available models from the dropdown."""
        assert self._model_switcher, "Controller not started"
        return self._model_switcher.list_available_models()

    def get_capabilities(self) -> ModelCapabilities:
        """Returns capabilities of the current model."""
        assert self._model_switcher, "Controller not started"
        return self._model_switcher.get_capabilities()

    # ═══════════════════════════════════════════════════════════════════════
    # File Operations
    # ═══════════════════════════════════════════════════════════════════════

    def upload_file(self, file_path: str | Path, wait: bool = True) -> UploadResult:
        """Uploads a file to the current conversation."""
        assert self._file_upload, "Controller not started"
        return self._file_upload.upload_file(file_path, wait_for_processing=wait)

    def upload_files(self, file_paths: Sequence[str | Path]) -> BatchUploadResult:
        """Uploads multiple files sequentially."""
        assert self._file_upload, "Controller not started"
        return self._file_upload.upload_files(file_paths)

    def upload_image(self, image_path: str | Path, prompt: str) -> UploadResult:
        """Uploads an image with an analysis prompt."""
        assert self._file_upload, "Controller not started"
        return self._file_upload.upload_image_with_prompt(image_path, prompt)

    def generate_image(
        self,
        prompt: str,
        format_preset: str | None = None,
        output_dir: str | Path | None = None,
        timeout: float = 180.0,
        model: str | None = None,
    ) -> ImageGenResult:
        """Generates an image via ChatGPT and saves the highest-resolution asset available."""
        assert self._conversation and self._page, "Controller not started"
        try:
            if model:
                self.switch_model(model)
            self.new_conversation()
            full_prompt = (
                f"Generate an image in {format_preset} format: {prompt}"
                if format_preset
                else prompt
            )
            response = self.send(full_prompt, timeout=timeout)
            if not response.get("has_image"):
                return ImageGenResult(
                    success=False,
                    response_text=response.get("text", ""),
                    error="No generated image detected in response",
                )

            import dataclasses
            import hashlib

            from .acquisition import AcquisitionManager

            cfg = self.config
            if output_dir:
                cfg = dataclasses.replace(cfg, custom_output_dir=Path(output_dir))
            cfg.output_dir.mkdir(parents=True, exist_ok=True)

            acq = AcquisitionManager(cfg)
            img_match = self._selectors.latest_image(self._page)
            prompt_hash = hashlib.sha256(full_prompt.encode("utf-8")).hexdigest()
            job_id = f"img_{int(time.time())}"
            temp_path, _ = acq.acquire(self._page, img_match.locator, job_id, prompt_hash)
            ext = ".png"
            try:
                from PIL import Image
                with Image.open(temp_path) as im:
                    fmt = (im.format or "PNG").upper()
                    ext = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}.get(fmt, ".png")
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)
            saved_path = acq.promote(temp_path, job_id, prompt_hash, ext)
            return ImageGenResult(
                success=True,
                saved_path=saved_path,
                response_text=response.get("text", ""),
            )
        except Exception as exc:  # noqa: BLE001
            self.log.error("GENERATE_IMAGE_FAILED error=%r", exc)
            return ImageGenResult(success=False, error=str(exc))

    # ═══════════════════════════════════════════════════════════════════════
    # Conversation Management
    # ═══════════════════════════════════════════════════════════════════════

    def new_conversation(self):
        """Creates a new chat."""
        assert self._conversation, "Controller not started"
        result = self._conversation.new_conversation()
        self._messages_in_chat = 0
        return result

    def list_conversations(self, max_count: int = 50) -> list[ConversationInfo]:
        """Lists conversations from the sidebar."""
        assert self._conversation, "Controller not started"
        return self._conversation.list_conversations(max_count)

    def navigate_to(self, identifier: str):
        """Navigate to a conversation by ID, URL, or title."""
        assert self._conversation, "Controller not started"
        result = self._conversation.navigate_to_conversation(identifier)
        self._messages_in_chat = 0
        return result

    def rename_conversation(self, conversation_id: str, new_title: str):
        """Renames a conversation."""
        assert self._conversation, "Controller not started"
        return self._conversation.rename_conversation(conversation_id, new_title)

    def delete_conversation(self, conversation_id: str):
        """Deletes a conversation."""
        assert self._conversation, "Controller not started"
        return self._conversation.delete_conversation(conversation_id)

    def export_conversation(self, output_path: str | Path | None = None) -> ExportedConversation:
        """Exports the current conversation to JSON."""
        assert self._conversation, "Controller not started"
        return self._conversation.export_conversation(output_path)

    def current_conversation(self) -> ConversationInfo:
        """Returns info about the active conversation."""
        assert self._conversation, "Controller not started"
        return self._conversation.get_current_conversation()

    # ═══════════════════════════════════════════════════════════════════════
    # Tool Monitoring
    # ═══════════════════════════════════════════════════════════════════════

    def wait_for_code_execution(self, timeout: float = 120.0) -> CodeExecutionResult:
        """Waits for Code Interpreter to finish and returns results."""
        assert self._tools, "Controller not started"
        return self._tools.wait_for_code_execution(timeout)

    def download_code_output(self, output_dir: str | Path) -> list[Path]:
        """Downloads files generated by Code Interpreter."""
        assert self._tools, "Controller not started"
        return self._tools.download_code_output(output_dir)

    def get_web_browsing_results(self) -> WebBrowsingResult:
        """Extracts web browsing results from the response."""
        assert self._tools, "Controller not started"
        return self._tools.extract_web_browsing_results()

    def read_canvas(self) -> str:
        """Reads content from the Canvas panel."""
        assert self._tools, "Controller not started"
        return self._tools.read_canvas_content()

    def active_tools(self) -> list[ToolType]:
        """Returns list of currently active tools."""
        assert self._tools, "Controller not started"
        return self._tools.detect_active_tools()

    # ═══════════════════════════════════════════════════════════════════════
    # Regenerate / Edit / Stop
    # ═══════════════════════════════════════════════════════════════════════

    def stop_generation(self) -> bool:
        """Stops the current response generation."""
        try:
            stop = self._selectors.stop_button(self._page)
            if stop:
                stop.locator.click(timeout=3000)
                time.sleep(0.5)
                self.log.info("GENERATION_STOPPED")
                return True
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
        return False

    def regenerate_response(self) -> bool:
        """Regenerates the last response."""
        try:
            regen = self._selectors.regenerate_button(self._page)
            if regen:
                regen.locator.click(timeout=3000)
                time.sleep(0.5)
                self.log.info("RESPONSE_REGENERATED")
                return True
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
        return False

    # ═══════════════════════════════════════════════════════════════════════
    # Status & Health
    # ═══════════════════════════════════════════════════════════════════════

    def status(self) -> ControllerStatus:
        """Returns a comprehensive status snapshot."""
        s = ControllerStatus()
        s.is_running = self._is_running

        if not self._is_running or not self._page:
            return s

        try:
            s.is_authenticated = self._session.is_authenticated(self._page) if self._session else False
            s.current_model = self.get_model() if self._model_switcher else ""
            s.current_url = self._page.url
            s.response_state = self._reader.detect_state().value if self._reader else ""
            s.active_tools = [t.value for t in self.active_tools()] if self._tools else []
            s.messages_in_chat = self._messages_in_chat

            conv = self.current_conversation()
            s.current_conversation = conv.title
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        return s

    def health_check(self) -> dict[str, Any]:
        """Runs a complete health check on the controller."""
        health: dict[str, Any] = {
            "browser_alive": False,
            "page_alive": False,
            "authenticated": False,
            "composer_available": False,
            "model_detected": "",
            "ok": False,
        }

        try:
            health["browser_alive"] = self._browser.health_check() if self._browser else False
            health["page_alive"] = bool(self._page and not self._page.is_closed())

            if health["page_alive"]:
                health["authenticated"] = self._session.is_authenticated(self._page) if self._session else False
                try:
                    self._selectors.composer(self._page)
                    health["composer_available"] = True
                except SelectorNotFound:
                    pass
                health["model_detected"] = self.get_model() if self._model_switcher else ""

            health["ok"] = all([
                health["browser_alive"],
                health["page_alive"],
                health["authenticated"],
                health["composer_available"],
            ])
        except Exception as exc:  # noqa: BLE001
            health["error"] = str(exc)

        return health

    # ═══════════════════════════════════════════════════════════════════════
    # Context Manager Support
    # ═══════════════════════════════════════════════════════════════════════

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False
