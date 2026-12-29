"""
Omni Deep UI Automation Engine
Provides 100% deep programmatic control over every button, sub-menu, modal,
and setting across all 131 web applications.
"""
from core.omni.deep_scanner import DeepUIScanner, UIElement, UIElementType
from core.omni.menu_navigator import MenuNavigator
from core.omni.modal_controller import ModalController
from core.omni.omni_controller import OmniController
from core.omni.settings_engine import SettingsEngine

__all__ = [
    "DeepUIScanner",
    "MenuNavigator",
    "ModalController",
    "OmniController",
    "SettingsEngine",
    "UIElement",
    "UIElementType",
]
