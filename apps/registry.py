"""
App Adapter Registry
Dynamically discovers, registers, and instantiates web application bots.
"""
from __future__ import annotations

import importlib
import logging
from pathlib import Path
from typing import Any

from core.base_bot import BaseWebAppBot

log = logging.getLogger("apps.registry")

APPS_ROOT = Path(__file__).resolve().parent


class AppRegistry:
    """Central registry and factory for all web application adapters."""

    def __init__(self):
        self._classes: dict[str, type[BaseWebAppBot]] = {}
        self._meta: dict[str, dict[str, Any]] = {}
        self._discovered = False

    def register(self, bot_cls: type[BaseWebAppBot]) -> None:
        """Explicitly registers an adapter class."""
        self._classes[bot_cls.app_id] = bot_cls
        self._meta[bot_cls.app_id] = {
            "app_id": bot_cls.app_id,
            "app_name": bot_cls.app_name,
            "category": bot_cls.category,
            "default_url": bot_cls.default_url,
            "capabilities": [str(c) for c in bot_cls.capabilities],
            "supported_browsers": bot_cls.supported_browsers,
        }
        log.debug("REGISTERED_APP_ADAPTER app=%s", bot_cls.app_id)

    def discover_all(self) -> None:
        """Scans the apps/ directory and imports all adapter modules."""
        if self._discovered:
            return

        for py_file in APPS_ROOT.rglob("adapter.py"):
            rel = py_file.relative_to(APPS_ROOT)
            parts = rel.parent.parts
            if not parts:
                continue

            mod_name = f"apps.{'.'.join(parts)}.adapter"
            try:
                mod = importlib.import_module(mod_name)
                for item_name in dir(mod):
                    item = getattr(mod, item_name)
                    if (
                        isinstance(item, type)
                        and issubclass(item, BaseWebAppBot)
                        and item is not BaseWebAppBot
                        and hasattr(item, "app_id")
                        and item.app_id != "base"
                    ):
                        self.register(item)
            except Exception as exc:  # noqa: BLE001
                log.warning("ADAPTER_IMPORT_FAILED module=%s error=%r", mod_name, exc)

        self._discovered = True

    def get_adapter(self, app_id: str) -> type[BaseWebAppBot]:
        """Returns the uninstantiated adapter class by app_id."""
        self.discover_all()
        clean_id = app_id.lower().strip()
        if clean_id not in self._classes:
            available = ", ".join(sorted(self._classes.keys()))
            raise KeyError(f"Unknown app '{app_id}'. Available apps: {available}")
        return self._classes[clean_id]

    def get_bot(self, app_id: str, **kwargs) -> BaseWebAppBot:
        """Instantiates an adapter by its app_id."""
        cls = self.get_adapter(app_id)
        return cls(**kwargs)

    def list_apps(self) -> list[dict[str, Any]]:
        """Returns list of metadata for all discovered apps."""
        self.discover_all()
        return list(self._meta.values())

    def is_registered(self, app_id: str) -> bool:
        self.discover_all()
        return app_id.lower().strip() in self._classes


# Global shared registry
registry = AppRegistry()
