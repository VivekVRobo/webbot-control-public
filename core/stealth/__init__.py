"""
Interaction & Opt-In Session Consistency Module
Provides `HumanMovement` (Bézier pointer trajectories and paced keystroke helpers)
and opt-in `StealthInjector` (disabled by default; no anti-bot bypasses).
"""
from core.stealth.human_input import HumanMovement
from core.stealth.injector import StealthInjector

__all__ = ["HumanMovement", "StealthInjector"]
