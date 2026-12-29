from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class EngineConfig:
    runtime_root: Path
    project_root: Path
    composer_timeout_seconds: int = 30
    submission_timeout_seconds: int = 30
    generation_timeout_seconds: int = 180
    download_timeout_seconds: int = 60
    job_deadline_seconds: int = 300
    execution_lease_seconds: int = 360
    lease_renewal_seconds: int = 15
    max_attempts: int = 4
    max_images_per_chat: int = 15
    inter_prompt_delay_seconds: float = 5.0
    pre_send_delay_seconds: float = 6.0
    aspect_ratio_tolerance: float = 0.02
    min_artifact_bytes: int = 10 * 1024
    default_aspect_ratio: str = "4:5"
    default_duplicate_policy: str = "ask"

    # ── Browser Selection (Chrome, Brave, Edge) ─────────────────────────────
    browser_name: str = "chrome"           # chrome, brave, edge/msedge, chromium
    browser_executable_path: str | None = None
    custom_profile_dir: Path | str | None = None
    custom_output_dir: Path | str | None = None
    use_system_profile: bool = False
    cdp_port: int | None = None
    headless: bool = False

    # ── Response Reading ────────────────────────────────────────────────────
    response_timeout_seconds: float = 300.0
    response_poll_interval: float = 1.0
    response_stable_threshold: int = 5
    stream_poll_interval: float = 0.5

    # ── Model Switching ─────────────────────────────────────────────────────
    model_switch_timeout_seconds: float = 10.0
    model_switch_retries: int = 3
    default_model: str = "GPT-4o"

    # ── File Upload ─────────────────────────────────────────────────────────
    upload_processing_timeout_seconds: float = 120.0
    upload_retries: int = 3
    inter_upload_delay_seconds: float = 2.0
    max_upload_size_mb: int = 512

    # ── Conversation Management ─────────────────────────────────────────────
    max_messages_per_conversation: int = 100
    conversation_export_dir: str = "exports"
    inter_turn_delay_seconds: float = 3.0

    # ── Error Handling & Recovery ───────────────────────────────────────────
    error_scan_interval_seconds: float = 5.0
    rate_limit_cooldown_seconds: float = 60.0
    captcha_wait_timeout_seconds: float = 300.0
    max_consecutive_errors: int = 10
    auto_recovery_enabled: bool = True

    # ── Tier 2: Generation Intelligence ────────────────────────────────────
    # Prompt quality analysis
    enable_prompt_quality_check: bool = True
    prompt_max_word_count: int = 350

    # Visual quality evaluation
    enable_visual_quality_check: bool = True
    quality_warn_threshold: float = 0.45
    min_quality_score: float = 0.0

    # Perceptual duplicate detection
    enable_perceptual_dedup: bool = True
    perceptual_hash_distance: int = 10

    # ── Tier 3: Production Automation & Orchestration ──────────────────────
    max_workers: int = 4
    max_queue_depth: int = 1000
    max_retry_load: int = 50
    starvation_guard_every_n: int = 10
    dashboard_refresh_seconds: float = 3.0

    retention_days_diagnostic: int = 30
    retention_days_failed: int = 14
    retention_days_audit: int = 90
    retention_days_temporary: int = 1
    default_publish_destination: str = "local"

    @property
    def profile_dir(self) -> Path:
        if self.use_system_profile or str(self.custom_profile_dir or "").lower() == "system":
            sys_p = get_system_browser_profile(self.browser_name)
            if sys_p:
                return sys_p
        if self.custom_profile_dir:
            return Path(self.custom_profile_dir)
        return self.runtime_root / "browser_profile"
    @property
    def state_dir(self) -> Path: return self.runtime_root / "state"
    @property
    def database_path(self) -> Path: return self.state_dir / "engine.db"
    @property
    def lock_path(self) -> Path: return self.state_dir / "engine.lock"
    @property
    def runs_dir(self) -> Path: return self.state_dir / "runs"
    @property
    def output_dir(self) -> Path:
        if self.custom_output_dir:
            return Path(self.custom_output_dir)
        return self.runtime_root / "generated_images"
    @property
    def quarantine_dir(self) -> Path: return self.runtime_root / "quarantine"
    @property
    def failed_dir(self) -> Path: return self.runtime_root / "failed"
    @property
    def logs_dir(self) -> Path: return self.runtime_root / "logs"
    @property
    def migrations_dir(self) -> Path: return Path(__file__).resolve().parent / "migrations"

    @property
    def exports_dir(self) -> Path: return self.runtime_root / "exports"

    def ensure_runtime_dirs(self) -> None:
        for path in (self.profile_dir, self.state_dir, self.runs_dir, self.output_dir,
                     self.quarantine_dir, self.failed_dir / "screenshots",
                     self.failed_dir / "html", self.failed_dir / "metadata",
                     self.logs_dir, self.exports_dir):
            path.mkdir(parents=True, exist_ok=True)

    def source_paths(self) -> dict[str, Path]:
        # Multi-batch mode: PROMPTS_BATCH_PATHS or POSTS_BATCH_PATHS
        env_multi = os.environ.get("PROMPTS_BATCH_PATHS") or os.environ.get("POSTS_BATCH_PATHS")
        if env_multi:
            paths = [Path(p.strip()) for p in env_multi.split(";") if p.strip()]
            result = {}
            for i, p in enumerate(paths):
                key = "generated_batch" if i == 0 else f"generated_batch_{i}"
                result[key] = p
            return result

        env_batch = os.environ.get("PROMPTS_BATCH_PATH") or os.environ.get("POSTS_BATCH_PATH")
        env_topic = os.environ.get("PROMPTS_TOPIC") or os.environ.get("POSTS_TOPIC")
        if env_batch and Path(env_batch).exists():
            batch_path = Path(env_batch)
        elif env_topic:
            topic_clean = env_topic.strip().upper().replace(" ", "_")
            cands = [
                self.runtime_root / "batches" / f"prompts_{topic_clean}.json",
                self.project_root / "batches" / f"prompts_{topic_clean}.json",
                self.runtime_root / f"prompts_{topic_clean}.json",
            ]
            batch_path = next((p for p in cands if p.exists()), cands[0])
        else:
            cands = [
                self.runtime_root / "prompts.json",
                self.project_root / "prompts.json",
                self.runtime_root / "batch.json",
            ]
            batch_path = next((p for p in cands if p.exists()), self.runtime_root / "prompts.json")

        return {
            "generated_batch": batch_path,
        }


def get_system_browser_profile(browser_name: str) -> Path | None:
    """Finds the user's regular daily browser profile directory on Windows."""
    name = (browser_name or "chrome").lower().strip()
    if name in ("brave", "brave-browser"):
        p = Path(os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\User Data"))
        if p.exists():
            return p
    elif name in ("chrome", "google-chrome"):
        p = Path(os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\User Data"))
        if p.exists():
            return p
    elif name in ("edge", "msedge", "microsoft-edge"):
        p = Path(os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\User Data"))
        if p.exists():
            return p
    return None


def default_config(**kwargs) -> EngineConfig:
    runtime_root = Path(kwargs.pop("runtime_root", Path(__file__).resolve().parent))
    project_root = Path(kwargs.pop("project_root", runtime_root.parent))
    if "browser_name" not in kwargs and "CHATGPT_BROWSER" in os.environ:
        kwargs["browser_name"] = os.environ["CHATGPT_BROWSER"]
    if "browser_executable_path" not in kwargs and "CHATGPT_BROWSER_PATH" in os.environ:
        kwargs["browser_executable_path"] = os.environ["CHATGPT_BROWSER_PATH"]
    return EngineConfig(runtime_root=runtime_root, project_root=project_root, **kwargs)
