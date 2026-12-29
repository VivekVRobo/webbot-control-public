"""Native Windows desktop automation package powered by UI Automation (pywinauto UIA backend)."""
from core.desktop.desktop_actor import DesktopActionResult, DesktopActor
from core.desktop.desktop_planner import DesktopPlanCache, DesktopPlanner, DesktopPlanRunResult
from core.desktop.platform_backend import DesktopBackend, UnsupportedPlatformBackend, get_platform_backend_name
from core.desktop.safety import DesktopSafetyGate
from core.desktop.screenshot import annotated_window_screenshot, capture_window_png
from core.desktop.uia_perceiver import DesktopElement, DesktopSnapshot, UIAPerceiver
from core.desktop.window_manager import DesktopWindow, WindowManager

__all__ = [
    "DesktopActionResult",
    "DesktopActor",
    "DesktopBackend",
    "DesktopElement",
    "DesktopPlanCache",
    "DesktopPlanRunResult",
    "DesktopPlanner",
    "DesktopSafetyGate",
    "DesktopSnapshot",
    "DesktopWindow",
    "UIAPerceiver",
    "UnsupportedPlatformBackend",
    "WindowManager",
    "annotated_window_screenshot",
    "capture_window_png",
    "get_platform_backend_name",
]
