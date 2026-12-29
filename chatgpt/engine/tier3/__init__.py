"""
Instagram Posts AI Studio — Tier 3: Production Automation & Orchestration

Public API re-exported for clean imports:

    from chatgpt.engine.tier3 import (
        CampaignManager,
        PriorityQueueManager,
        DependencyGraph,
        Scheduler,
        ResourceMonitor,
        BatchController,
        PublishingPipeline,
        StorageManager,
        TerminalDashboard,
    )
"""

from .batch_controller import BatchController
from .campaign_manager import CampaignManager
from .dashboard import TerminalDashboard
from .dependency_graph import CircularDependencyError, DependencyGraph
from .priority_queue import PriorityQueueManager
from .publishing_pipeline import PublishingPipeline
from .resource_monitor import ResourceMonitor
from .scheduler import Scheduler
from .storage_manager import StorageManager

__all__ = [
    "BatchController",
    "CampaignManager",
    "CircularDependencyError",
    "DependencyGraph",
    "PriorityQueueManager",
    "PublishingPipeline",
    "ResourceMonitor",
    "Scheduler",
    "StorageManager",
    "TerminalDashboard",
]
