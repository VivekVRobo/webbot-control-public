"""
DATR Runtime — Execution Context
Carries all runtime dependencies needed by step executors, adapters, and verifiers.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from playwright.sync_api import BrowserContext, Page

    from core.state.store import StateStore


@dataclass
class ExecutionContext:
    """
    The execution context passed to every step executor, adapter, and verifier.
    Carries browser state, persistence, and runtime metadata.
    """
    # Browser
    page: Page | None = None
    browser_context: BrowserContext | None = None

    # Persistence
    store: StateStore | None = None

    # Identity
    mission_id: str = ""
    workflow_id: str = ""
    job_id: str = ""
    worker_id: str = ""
    app_id: str = ""

    # State tracking
    url_before: str = ""
    attempt_count: int = 0

    # Runtime configuration
    headless: bool = True
    slow_mo: int = 0
    timeout_ms: int = 30000

    # Step-scoped variables (resolved from workflow variables + mission inputs)
    variables: dict[str, Any] = field(default_factory=dict)

    # Artifact output directory
    output_dir: str = "./output"

    # Additional metadata
    metadata: dict[str, Any] = field(default_factory=dict)

    def snapshot_url(self) -> None:
        """Capture current URL for before/after comparison."""
        if self.page:
            self.url_before = self.page.url

    def resolve(self, template: str) -> str:
        """Resolve {variable} and {{variable}} placeholders in a string."""
        result = template
        for key, value in self.variables.items():
            val = str(value)
            result = result.replace(f"{{{{{key}}}}}", val)
            result = result.replace(f"{{{key}}}", val)
        return result
