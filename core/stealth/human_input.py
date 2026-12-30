"""
Human Input & Biometric Movement Simulator
Generates cubic Bézier mouse movement paths with realistic acceleration,
deceleration, micro-overshoots, and Gaussian keystroke distributions.
"""
from __future__ import annotations

import logging
import math
import random
import time
from typing import Any

from playwright.sync_api import ElementHandle, Locator, Page

log = logging.getLogger(__name__)


def _bezier_point(p0: float, p1: float, p2: float, p3: float, t: float) -> float:
    """Computes a single coordinate on a cubic Bézier curve at parameter t in [0, 1]."""
    return (
        (1 - t) ** 3 * p0
        + 3 * (1 - t) ** 2 * t * p1
        + 3 * (1 - t) * t ** 2 * p2
        + t ** 3 * p3
    )


class HumanMovement:
    """Simulates realistic human mouse trajectories and keystroke dynamics."""

    @staticmethod
    def move_mouse(page: Page, target_x: float, target_y: float, steps: int = 25) -> None:
        """Moves the mouse to (target_x, target_y) using a cubic Bézier curve."""
        # Estimate current mouse position (default to center or random corner if unknown)
        start_x = random.uniform(100, 400)
        start_y = random.uniform(100, 300)

        # Control points deviate outward perpendicularly to simulate wrist arc
        dx = target_x - start_x
        dy = target_y - start_y
        dist = math.hypot(dx, dy)

        if dist < 10:
            page.mouse.move(target_x, target_y)
            return

        # Random control point deviations
        ctrl1_x = start_x + dx * 0.25 + random.uniform(-dist * 0.15, dist * 0.15)
        ctrl1_y = start_y + dy * 0.25 + random.uniform(-dist * 0.15, dist * 0.15)
        ctrl2_x = start_x + dx * 0.75 + random.uniform(-dist * 0.1, dist * 0.1)
        ctrl2_y = start_y + dy * 0.75 + random.uniform(-dist * 0.1, dist * 0.1)

        for i in range(1, steps + 1):
            t = i / steps
            # Ease-out cubic for realistic deceleration at destination
            ease_t = 1 - (1 - t) ** 3
            cx = _bezier_point(start_x, ctrl1_x, ctrl2_x, target_x, ease_t)
            cy = _bezier_point(start_y, ctrl1_y, ctrl2_y, target_y, ease_t)
            page.mouse.move(cx, cy)
            time.sleep(random.uniform(0.003, 0.012))

    @staticmethod
    def human_click(target: Any, locator_or_delay: Any = None, pre_delay: float = 0.12, timeout: float = 2500) -> None:
        """Hovers over the target element with slight offset before clicking. Supports (locator) or (page, locator)."""
        if hasattr(target, "mouse") and hasattr(target, "goto"):
            # Called as human_click(page, locator)
            locator = locator_or_delay
        else:
            # Called as human_click(locator, pre_delay)
            locator = target
            if isinstance(locator_or_delay, (int, float)):
                pre_delay = float(locator_or_delay)

        try:
            box = locator.bounding_box(timeout=min(timeout, 800))
            if box:
                # Click with natural random offset away from exact center
                offset_x = box["width"] * random.uniform(0.35, 0.65)
                offset_y = box["height"] * random.uniform(0.35, 0.65)
                locator.hover(position={"x": offset_x, "y": offset_y}, timeout=timeout)
                time.sleep(random.uniform(pre_delay, pre_delay + 0.15))
                locator.click(position={"x": offset_x, "y": offset_y}, timeout=timeout)
                return
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        try:
            locator.click(timeout=timeout)
        except Exception:
            from core.durability.autonomous_remediator import AutonomousRemediator
            page_obj = getattr(locator, "page", None) or (target if hasattr(target, "mouse") else None)
            if page_obj:
                ok = AutonomousRemediator.escalated_click(page_obj, locator)
                if not ok:
                    raise
            else:
                raise

    @staticmethod
    def type_text(
        target: Locator | ElementHandle | Page,
        text: str,
        mean_delay: float = 0.045,
        std_delay: float = 0.018,
        paste_threshold: int = 350,
    ) -> None:
        """Types text with Gaussian-distributed key press latency (uses insert_text for long/multiline text)."""
        if len(text) > paste_threshold or "\n" in text:
            # Long or multiline blocks: insert cleanly without triggering Enter submit on chat composers
            if isinstance(target, Page):
                target.keyboard.insert_text(text)
            else:
                page_obj = getattr(target, "page", None)
                if page_obj is not None:
                    try:
                        is_ce = target.evaluate("el => el.getAttribute('contenteditable') === 'true' || Boolean(el.isContentEditable)")
                        if is_ce:
                            page_obj.keyboard.insert_text(text)
                            return
                    except Exception as _exc:  # noqa: BLE001
                        log.debug("Ignored error: %r", _exc)
                try:
                    target.fill(text)
                except Exception:  # noqa: BLE001
                    if page_obj is not None:
                        page_obj.keyboard.insert_text(text)
            return

        for char in text:
            # Gaussian delay with clamping
            delay = max(0.015, random.gauss(mean_delay, std_delay))

            # Contextual micro-pauses
            if char in ("\n", ".", "?", "!"):
                delay += random.uniform(0.12, 0.30)
            elif char in (",", ";", ":", "-"):
                delay += random.uniform(0.06, 0.15)
            elif char.isupper():
                delay += random.uniform(0.03, 0.07)

            page_obj = target if isinstance(target, Page) else getattr(target, "page", None)
            if page_obj:
                page_obj.keyboard.type(char, delay=int(delay * 1000))
            elif isinstance(target, Locator):
                try:
                    target.press_sequentially(char, delay=int(delay * 1000))
                except Exception:  # noqa: BLE001
                    target.type(char, delay=int(delay * 1000))
            elif isinstance(target, Page):
                target.keyboard.type(char, delay=int(delay * 1000))
            else:
                target.type(char, delay=int(delay * 1000))
