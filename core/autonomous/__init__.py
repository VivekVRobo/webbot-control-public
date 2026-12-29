"""
Universal Autonomous Web Engine
Enables inspection, semantic intent matching, and interaction with arbitrary web applications.
"""
from core.autonomous.actor import AutonomousActor
from core.autonomous.inspector import InteractiveElement, PageInspector
from core.autonomous.learner import AutonomousLearner
from core.autonomous.matcher import IntentMatcher, MatchResult

__all__ = [
    "AutonomousActor",
    "AutonomousLearner",
    "IntentMatcher",
    "InteractiveElement",
    "MatchResult",
    "PageInspector",
]
