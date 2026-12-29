"""
ChatGPT Full-Capability Engine — Production Model Switcher

Switches between ChatGPT models (GPT-4o, GPT-4o-mini, o1, o3, etc.)
with verification, retry logic, and model capability detection.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from .selectors import ChatGPTSelectors, SelectorNotFound

log = logging.getLogger(__name__)


class ModelFamily(StrEnum):
    """Known ChatGPT model families."""
    GPT_4O = "gpt-4o"
    GPT_4O_MINI = "gpt-4o-mini"
    GPT_4_5 = "gpt-4.5"
    O1 = "o1"
    O1_MINI = "o1-mini"
    O1_PRO = "o1-pro"
    O3 = "o3"
    O3_MINI = "o3-mini"
    O4_MINI = "o4-mini"
    GPT_4 = "gpt-4"
    AUTO = "auto"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ModelCapabilities:
    """What a model can do."""
    family: ModelFamily
    display_name: str
    supports_images: bool = True
    supports_files: bool = True
    supports_code_interpreter: bool = True
    supports_web_browsing: bool = True
    supports_canvas: bool = True
    supports_thinking: bool = False
    supports_voice: bool = True
    max_context_tokens: int = 128000


# Known model capabilities registry
MODEL_CAPABILITIES: dict[ModelFamily, ModelCapabilities] = {
    ModelFamily.GPT_4O: ModelCapabilities(
        family=ModelFamily.GPT_4O, display_name="GPT-4o",
        supports_thinking=False,
    ),
    ModelFamily.GPT_4O_MINI: ModelCapabilities(
        family=ModelFamily.GPT_4O_MINI, display_name="GPT-4o mini",
        supports_canvas=False,
    ),
    ModelFamily.GPT_4_5: ModelCapabilities(
        family=ModelFamily.GPT_4_5, display_name="GPT-4.5",
        supports_thinking=False,
    ),
    ModelFamily.O1: ModelCapabilities(
        family=ModelFamily.O1, display_name="o1",
        supports_images=False, supports_thinking=True,
    ),
    ModelFamily.O1_MINI: ModelCapabilities(
        family=ModelFamily.O1_MINI, display_name="o1-mini",
        supports_images=False, supports_thinking=True,
    ),
    ModelFamily.O1_PRO: ModelCapabilities(
        family=ModelFamily.O1_PRO, display_name="o1-pro",
        supports_images=False, supports_thinking=True,
    ),
    ModelFamily.O3: ModelCapabilities(
        family=ModelFamily.O3, display_name="o3",
        supports_thinking=True,
    ),
    ModelFamily.O3_MINI: ModelCapabilities(
        family=ModelFamily.O3_MINI, display_name="o3-mini",
        supports_thinking=True,
    ),
    ModelFamily.O4_MINI: ModelCapabilities(
        family=ModelFamily.O4_MINI, display_name="o4-mini",
        supports_thinking=True,
    ),
}


@dataclass
class SwitchResult:
    """Result of a model switch operation."""
    success: bool
    previous_model: str
    target_model: str
    actual_model: str
    attempts: int
    error: str = ""


class ModelSwitcher:
    """
    Production-grade ChatGPT model switcher.

    Features:
    - Detects currently active model from UI
    - Switches to any available model via dropdown
    - Verifies switch success via UI confirmation
    - Maps model display names to ModelFamily enums
    - Provides capability queries (can this model generate images?)
    - Retry logic with exponential backoff
    - Handles dropdown animation delays
    """

    def __init__(self, page: Any, selectors: ChatGPTSelectors):
        self.page = page
        self.selectors = selectors
        self.log = logging.getLogger("chatgpt.engine.model_switcher")

    # ═══════════════════════════════════════════════════════════════════════
    # Model Detection
    # ═══════════════════════════════════════════════════════════════════════

    def detect_current_model(self) -> str:
        """Reads the currently active model name from the ChatGPT UI."""
        try:
            switcher = self.selectors.model_switcher(self.page)
            if switcher:
                text = switcher.locator.inner_text().strip()
                self.log.debug("MODEL_DETECTED raw_text='%s'", text)
                return text
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        # Fallback: check page title or header
        try:
            title = self.page.title()
            for model_name in ["GPT-4o", "GPT-4", "o1", "o3", "o4"]:
                if model_name.lower() in title.lower():
                    return model_name
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        return "unknown"

    def detect_model_family(self) -> ModelFamily:
        """Detects the ModelFamily enum for the current model."""
        name = self.detect_current_model().lower()
        return self._name_to_family(name)

    def get_capabilities(self, model: ModelFamily | None = None) -> ModelCapabilities:
        """Returns capabilities for the specified or current model."""
        if model is None:
            model = self.detect_model_family()
        return MODEL_CAPABILITIES.get(model, ModelCapabilities(
            family=model, display_name=str(model),
        ))

    def list_available_models(self) -> list[str]:
        """Opens the model dropdown and reads all available model options."""
        models: list[str] = []
        try:
            # Open the model switcher dropdown
            switcher = self.selectors.model_switcher(self.page)
            if not switcher:
                self.log.warning("MODEL_SWITCHER_NOT_FOUND")
                return models

            switcher.locator.click()
            time.sleep(0.8)  # Wait for dropdown animation

            # Read all model options
            options = self.selectors.model_options(self.page)
            for option in options:
                try:
                    text = option.locator.inner_text().strip()
                    if text:
                        models.append(text)
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Skipping item after error: %r", _exc)
                    continue

            # Close dropdown by pressing Escape
            self.page.keyboard.press("Escape")
            time.sleep(0.3)

        except Exception as exc:  # noqa: BLE001
            self.log.warning("LIST_MODELS_ERROR error=%r", exc)
            try:
                self.page.keyboard.press("Escape")
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)

        return models

    # ═══════════════════════════════════════════════════════════════════════
    # Model Switching
    # ═══════════════════════════════════════════════════════════════════════

    def switch_model(self, target_model: str, max_retries: int = 3) -> SwitchResult:
        """
        Switches ChatGPT to the specified model.

        Args:
            target_model: Model name (e.g., "GPT-4o", "o1", "o3-mini")
            max_retries: Maximum switch attempts

        Returns:
            SwitchResult with success/failure details
        """
        previous = self.detect_current_model()

        # Check if already on target model
        if self._models_match(previous, target_model):
            self.log.info("MODEL_ALREADY_ACTIVE model='%s'", previous)
            return SwitchResult(
                success=True, previous_model=previous,
                target_model=target_model, actual_model=previous, attempts=0,
            )

        for attempt in range(1, max_retries + 1):
            try:
                self.log.info("MODEL_SWITCH_ATTEMPT attempt=%d target='%s'", attempt, target_model)

                # Step 1: Open the model selector dropdown
                switcher = self.selectors.model_switcher(self.page)
                if not switcher:
                    raise SelectorNotFound("Model switcher not found in UI")

                switcher.locator.click()
                time.sleep(1.0)  # Wait for dropdown to fully render

                # Step 2: Find and click the target model option
                clicked = False

                # Strategy 1: Direct text match in menu items
                options = self.page.locator('[role="menuitem"], [role="option"], li, div[class*="model"]')
                count = options.count()
                for i in range(count):
                    try:
                        opt = options.nth(i)
                        text = opt.inner_text().strip().lower()
                        if self._models_match(text, target_model):
                            opt.click(timeout=3000)
                            clicked = True
                            break
                    except Exception as _exc:  # noqa: BLE001
                        log.debug("Skipping item after error: %r", _exc)
                        continue

                # Strategy 2: Broader text search if Strategy 1 failed
                if not clicked:
                    try:
                        option = self.page.locator(f':has-text("{target_model}")').first
                        if option.is_visible():
                            option.click(timeout=3000)
                            clicked = True
                    except Exception as _exc:  # noqa: BLE001
                        log.debug("Ignored error: %r", _exc)

                # Strategy 3: Use keyboard navigation
                if not clicked:
                    try:
                        # Type to filter in search-enabled dropdowns
                        self.page.keyboard.type(target_model[:6], delay=50)
                        time.sleep(0.5)
                        self.page.keyboard.press("Enter")
                        clicked = True
                    except Exception as _exc:  # noqa: BLE001
                        log.debug("Ignored error: %r", _exc)

                if not clicked:
                    self.page.keyboard.press("Escape")
                    time.sleep(0.3)
                    continue

                time.sleep(1.5)  # Wait for model switch to take effect

                # Step 3: Verify the switch
                actual = self.detect_current_model()
                if self._models_match(actual, target_model):
                    self.log.info("MODEL_SWITCH_SUCCESS from='%s' to='%s' attempts=%d",
                                 previous, actual, attempt)
                    return SwitchResult(
                        success=True, previous_model=previous,
                        target_model=target_model, actual_model=actual, attempts=attempt,
                    )

                self.log.warning("MODEL_SWITCH_VERIFY_FAILED expected='%s' actual='%s'",
                                 target_model, actual)

            except Exception as exc:  # noqa: BLE001
                self.log.warning("MODEL_SWITCH_ATTEMPT_FAILED attempt=%d error=%r", attempt, exc)
                try:
                    self.page.keyboard.press("Escape")
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Ignored error: %r", _exc)
                time.sleep(1.0 * attempt)

        actual = self.detect_current_model()
        return SwitchResult(
            success=False, previous_model=previous,
            target_model=target_model, actual_model=actual,
            attempts=max_retries, error=f"Failed to switch to {target_model} after {max_retries} attempts",
        )

    # ═══════════════════════════════════════════════════════════════════════
    # Internal Helpers
    # ═══════════════════════════════════════════════════════════════════════

    @staticmethod
    def _name_to_family(name: str) -> ModelFamily:
        """Maps a display name to a ModelFamily enum."""
        name = name.lower().strip()
        if "o4-mini" in name:
            return ModelFamily.O4_MINI
        if "o3-mini" in name:
            return ModelFamily.O3_MINI
        if "o3" in name:
            return ModelFamily.O3
        if "o1-pro" in name:
            return ModelFamily.O1_PRO
        if "o1-mini" in name:
            return ModelFamily.O1_MINI
        if "o1" in name:
            return ModelFamily.O1
        if "4.5" in name:
            return ModelFamily.GPT_4_5
        if "4o-mini" in name or "4o mini" in name:
            return ModelFamily.GPT_4O_MINI
        if "4o" in name:
            return ModelFamily.GPT_4O
        if "4" in name:
            return ModelFamily.GPT_4
        if "auto" in name:
            return ModelFamily.AUTO
        return ModelFamily.UNKNOWN

    @staticmethod
    def _models_match(a: str, b: str) -> bool:
        """Fuzzy model name comparison — handles display name variations."""
        def normalize(s: str) -> str:
            s = s.lower().strip()
            s = re.sub(r"[^a-z0-9.]", "", s)
            return s

        na, nb = normalize(a), normalize(b)
        if na == nb:
            return True
        # Handle partial matches
        return na in nb or nb in na
