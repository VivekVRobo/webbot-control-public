"""
ChatGPT Micro-Adapter
Connects the full-capability ChatGPT browser automation engine into the universal BaseWebAppBot platform.
"""
from __future__ import annotations

import logging
from collections.abc import Generator
from pathlib import Path
from typing import Any, ClassVar

from chatgpt.config import default_config
from chatgpt.engine.controller import ChatGPTController
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus

log = logging.getLogger(__name__)


class ChatGPTBot(BaseWebAppBot):
    """Production ChatGPT automation adapter supporting chat, streaming, file upload, DALL-E, and model switching."""

    app_id = "chatgpt"
    app_name = "ChatGPT"
    category = "ai"
    default_url = "https://chatgpt.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.CHAT,
        BotCapability.STREAM,
        BotCapability.FILE_UPLOAD,
        BotCapability.IMAGE_GEN,
        BotCapability.MODEL_SWITCH,
        BotCapability.WEB_SEARCH,
        BotCapability.CANVAS,
        BotCapability.CODE_INTERPRETER,
        BotCapability.CONVERSATION_MANAGEMENT,
        BotCapability.EXPORT,
    ]

    def __init__(
        self,
        browser_name: str = "chrome",
        account_name: str = "default",
        profile_dir: str | None = None,
        shared_profile: bool = True,
        isolated: bool = False,
        headless: bool = False,
        **kwargs,
    ):
        super().__init__(
            browser_name=browser_name,
            account_name=account_name,
            profile_dir=profile_dir,
            shared_profile=shared_profile,
            isolated=isolated,
            headless=headless,
            **kwargs,
        )

        cfg_kwargs = {
            "browser_name": self.browser_name,
            "headless": self.headless,
        }
        if self.profile_dir:
            cfg_kwargs["custom_profile_dir"] = Path(self.profile_dir)
        self.engine_config = default_config(**cfg_kwargs)
        self.controller = ChatGPTController(self.engine_config)

    def start(self) -> Any:
        page = self.controller.start()
        self.page = page
        self._is_started = True
        return page

    def close(self) -> None:
        self.controller.close()
        self.page = None
        self._is_started = False

    def health_check(self) -> HealthStatus:
        raw_health = self.controller.health_check() if self.controller else {}
        page = self.page or getattr(self.controller, "_page", None)
        is_authed = False
        is_guest = False
        if self.controller and getattr(self.controller, "_is_running", False) and page:
            try:
                is_authed = self.controller.session.is_authenticated(page)
                is_guest = self.controller.session.is_guest_mode(page)
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)

        return HealthStatus(
            ok=is_authed,
            browser_alive=raw_health.get("browser_alive", False),
            authenticated=is_authed,
            active_url=page.url if page else "",
            app_id=self.app_id,
            details={
                **raw_health,
                "authenticated": is_authed,
                "is_guest_mode": is_guest,
            },
        )

    def authenticate(self, manual: bool = False) -> bool:
        if not self._is_started:
            self.start()
        if manual:
            self.controller.login(manual=True)
            return self.health_check().authenticated
        return self.health_check().authenticated

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action == "send":
            msg = kwargs.get("message") or kwargs.get("prompt") or kwargs.get("payload") or ""
            model = kwargs.get("model")
            timeout = kwargs.get("timeout", 300.0)

            # Check if authenticated or in guest mode
            if not self.controller.session.is_authenticated(self.page):
                if self.controller.session.is_guest_mode(self.page):
                    self.log.info("CHATGPT_RUNNING_GUEST_MODE")
                else:
                    raise RuntimeError(
                        "ChatGPT is not accessible. Please run 'python bot.py chatgpt login' to authenticate your account."
                    )

            res = self.controller.send(msg, timeout=timeout, model=model)
            return BotResult(
                success=res.get("complete", True),
                text=res.get("text", ""),
                data=res,
                action="send",
            )

        elif action == "upload":
            file_path = kwargs.get("file_path") or kwargs.get("path") or kwargs.get("payload") or ""
            prompt = kwargs.get("prompt") or ""
            if not file_path:
                return BotResult(success=False, error="No file path provided.", action="upload")
            res = self.controller.upload_file(file_path, wait=True)
            response_text = ""
            if res.success and prompt:
                send_res = self.controller.send(prompt, timeout=kwargs.get("timeout", 300.0), model=kwargs.get("model"))
                response_text = send_res.get("text", "")
            return BotResult(
                success=res.success,
                text=response_text or (f"Uploaded {res.file_name} ({res.file_size} bytes)" if res.success else ""),
                data={
                    "file_name": res.file_name,
                    "file_path": res.file_path,
                    "file_size": res.file_size,
                    "mime_type": res.mime_type,
                    "status": str(res.status),
                    "strategy": res.strategy,
                },
                error=res.error or None,
                action="upload",
            )

        elif action == "image":
            prompt = kwargs.get("prompt") or kwargs.get("message") or kwargs.get("payload") or ""
            fmt = kwargs.get("format") or None
            output_dir = kwargs.get("output_dir") or None
            res = self.controller.generate_image(
                prompt,
                format_preset=fmt,
                output_dir=output_dir,
                timeout=kwargs.get("timeout", 180.0),
                model=kwargs.get("model"),
            )
            return BotResult(
                success=res.success,
                text=f"Generated image: {res.saved_path}" if res.saved_path else res.response_text,
                data={"saved_path": str(res.saved_path) if res.saved_path else None},
                error=res.error or None,
                action="image",
            )

        elif action == "switch_model":
            model_name = kwargs.get("model") or kwargs.get("payload") or ""
            res = self.controller.switch_model(model_name)
            return BotResult(
                success=res.success,
                text=f"Switched model to {res.actual_model}",
                data={
                    "model": res.actual_model,
                    "previous_model": res.previous_model,
                    "target_model": res.target_model,
                    "attempts": res.attempts,
                },
                error=res.error or None,
                action="switch_model",
            )

        elif action in ("new_chat", "reset"):
            res = self.controller.new_conversation()
            return BotResult(
                success=res.success,
                text="New ChatGPT conversation started" if res.success else "",
                data={"conversation_id": res.conversation_id},
                error=res.error or None,
                action="new_chat",
            )

        elif action in ("history", "list_conversations", "conversations"):
            convs = self.controller.list_conversations()
            lines = [f"Found {len(convs)} conversations:"] + [
                f"  • {c.title} (ID: {c.conversation_id})" for c in convs[:15]
            ]
            return BotResult(
                success=True,
                text="\n".join(lines),
                data={"conversations": [{"title": c.title, "url": c.url, "id": c.conversation_id} for c in convs]},
                action="list_conversations",
            )

        elif action == "open_conversation":
            target = kwargs.get("chat_id") or kwargs.get("payload") or ""
            res = self.controller.navigate_to(target)
            return BotResult(
                success=res.success,
                text=f"Opened conversation {res.conversation_id or target}" if res.success else "",
                data={"conversation_id": res.conversation_id, "title": res.title},
                error=res.error or None,
                action="open_conversation",
            )

        elif action == "stop":
            stopped = self.controller.stop_generation()
            return BotResult(success=stopped, text="Stop generation signal dispatched", action="stop")

        elif action == "export":
            out_file = kwargs.get("output_path") or kwargs.get("payload") or "chat_export.json"
            res = self.controller.export_conversation(out_file)
            return BotResult(
                success=True,
                text=f"Exported {res.total_turns} turns to {out_file}",
                data={"turns": res.total_turns, "file": out_file},
                action="export",
            )

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def stream(self, message: str, **kwargs) -> Generator[str, None, None]:
        if not self._is_started:
            self.start()
        model = kwargs.get("model")
        if model:
            self.controller.switch_model(model)
        timeout = kwargs.get("timeout", 300.0)
        yield from self.controller.stream(message, timeout=timeout)
