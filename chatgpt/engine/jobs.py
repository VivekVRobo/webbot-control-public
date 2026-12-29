from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

from chatgpt.config import EngineConfig
from chatgpt.models import ArtifactMetadata, ImageJob, JobStatus
from chatgpt.models.campaign import StorageClass

from .acquisition import AcquisitionManager
from .artifacts import ArtifactStore
from .browser import BrowserController
from .canvas_adapter import CanvasAdapter, CanvasStrategy
from .composer import RobustComposer
from .failure_intelligence import FailureIntelligenceStore
from .prompts import SourceLoad, load_sources
from .provider import ChatGPTImageProvider
from .reconciliation import reconcile
from .recovery import (
    AuthenticationRequired,
    FailureBudget,
    GenerationTimeout,
    InvalidInput,
    RecoveryManager,
    UiIncompatible,
    classify,
    retry_delay,
)
from .result_extractor import ResultExtractor
from .selectors import ChatGPTSelectors
from .session import SessionManager
from .state import StateStore
from .telemetry import write_diagnostic
from .tier2.adaptive_healing import AdaptiveHealer
from .tier2.duplicate_detector import PerceptualDuplicateDetector
from .tier2.prompt_quality import PromptQualityAnalyzer
from .tier2.quality_evaluator import VisualQualityEvaluator
from .tier3.batch_controller import BatchController
from .tier3.priority_queue import PriorityQueueManager
from .tier3.publishing_pipeline import PublishingPipeline
from .tier3.storage_manager import StorageManager
from .validation import ArtifactValidationError, validate_artifact, validate_prompt

log = logging.getLogger(__name__)


class StopRequested(RuntimeError):
    pass


class JobManager:
    def __init__(self, config: EngineConfig, store: StateStore):
        self.config = config
        self.store = store
        self.log = logging.getLogger("instagram.chatgpt.engine")
        self.acquisition = AcquisitionManager(config)
        self.artifact_store = ArtifactStore(config)
        self.composer: RobustComposer | None = None
        self.result_extractor = ResultExtractor(self.acquisition, self.artifact_store)
        self.canvas_adapter = CanvasAdapter(self.artifact_store)
        self.recovery_manager = RecoveryManager()
        self.failure_intel = FailureIntelligenceStore(config)
        self.failure_budget = FailureBudget()
        self.healer = AdaptiveHealer()
        self._last_lease_renewal = 0.0

    def prepare(self, sources: list[str]) -> tuple[list[SourceLoad], dict[str, int]]:
        loads = load_sources(self.config, sources)
        imported = 0
        for load in loads:
            snapshot_id = self.store.record_snapshot(load.snapshot)
            imported += self.store.import_jobs(snapshot_id, load.jobs)
        recon = reconcile(self.store, self.config, self.acquisition)
        return loads, {"imported": imported, **recon}

    @staticmethod
    def row_to_job(row: Any) -> ImageJob:
        return ImageJob(job_id=row["job_id"], source_type=row["source_type"], source_file=row["source_file"],
                        source_index=row["source_index"], source_record_id=row["source_record_id"],
                        project_id=row["project_id"], sequence_id=row["sequence_id"], sequence_index=row["sequence_index"],
                        visual_prompt=row["visual_prompt"], negative_prompt=row["negative_prompt"],
                        requested_format=row["requested_format"], requested_aspect_ratio=row["requested_aspect_ratio"],
                        final_prompt=row["final_prompt"], prompt_hash=row["prompt_hash"], status=JobStatus(row["status"]))

    def _duplicate_decision(self, job: ImageJob, policy: str, run_id: str) -> str:
        if self.store.duplicate_count(job.prompt_hash) < 2:
            return "GENERATE"
        existing = self.store.decision("prompt_hash", job.prompt_hash)
        if existing:
            return existing
        decision = policy.upper()
        if policy == "ask":
            raw = input(f"Duplicate final prompt for {job.job_id}. [g]enerate / [s]kip / s[t]op: ").strip().lower()
            decision = {"g": "GENERATE", "s": "SKIP", "t": "STOP"}.get(raw, "STOP")
        self.store.save_decision("prompt_hash", job.prompt_hash, decision, run_id, f"duplicate for {job.job_id}")
        return decision

    def _heartbeat(self, job_id: str, worker_id: str, claim_token: str | None = None) -> None:
        if time.monotonic() - self._last_lease_renewal >= self.config.lease_renewal_seconds:
            self.store.renew_lease(job_id, worker_id, claim_token=claim_token)
            self._last_lease_renewal = time.monotonic()

    def _provider(self, page: Any) -> ChatGPTImageProvider:
        selectors = ChatGPTSelectors()
        return ChatGPTImageProvider(page=page, config=self.config, selectors=selectors,
                                     session=SessionManager(selectors))

    def _recover_browser(self, browser: BrowserController, provider: ChatGPTImageProvider, attempt: int, code: str) -> ChatGPTImageProvider:
        self.log.warning("BROWSER_RECOVERY_ATTEMPT attempt=%d code=%s", attempt, code)
        try:
            if attempt == 1:
                return self._provider(browser.restart_page())
            try:
                return self._provider(browser.restart_context())
            except Exception:  # noqa: BLE001
                self.log.warning("RECOVERY level=browser_restart")
                return self._provider(browser.restart_browser())
        except Exception as recovery_error:  # noqa: BLE001
            self.log.warning("RECOVERY_FAILED code=%s error=%r", code, recovery_error)
            return provider

    def _check_deadline(self, started: float) -> None:
        if time.monotonic() - started > self.config.job_deadline_seconds:
            raise TimeoutError(f"Whole-job deadline exceeded ({self.config.job_deadline_seconds}s)")

    def _execute_job(self, row: Any, browser: BrowserController, provider: ChatGPTImageProvider, run_id: str, worker_id: str,
                     duplicate_policy: str) -> ChatGPTImageProvider:
        job = self.row_to_job(row)
        claim_token = row.get("claim_token")
        started = time.monotonic()
        try:
            validate_prompt(job.final_prompt)
            if self.config.enable_prompt_quality_check:
                pq_analyzer = PromptQualityAnalyzer(max_word_count=self.config.prompt_max_word_count)
                pq_report = pq_analyzer.analyze(job.final_prompt, job.job_id)
                self.store.record_prompt_quality_report(job.job_id, run_id, pq_report)
                if not pq_report.is_submittable:
                    raise ValueError(f"Prompt Quality Analyzer rejected prompt: {[i.detail for i in pq_report.issues]}")

            self.store.transition(job.job_id, JobStatus.PROMPT_READY, run_id)
            decision = self._duplicate_decision(job, duplicate_policy, run_id)
            if decision == "STOP":
                self.log.info("JOB_PAUSED id=%s reason=duplicate_prompt_stopped", job.job_id)
                self.store.transition(job.job_id, JobStatus.PAUSED, run_id)
                self.store.release_claim(job.job_id, "PAUSED", claim_token=claim_token, worker_id=worker_id)
                raise StopRequested("Operator stopped at duplicate prompt")
            if decision == "SKIP":
                self.log.info("JOB_SKIPPED id=%s reason=duplicate_prompt_skipped", job.job_id)
                self.store.transition(job.job_id, JobStatus.SKIPPED, run_id)
                self.store.release_claim(job.job_id, "SKIPPED", claim_token=claim_token, worker_id=worker_id)
                return provider
            self.store.transition(job.job_id, JobStatus.BROWSER_READY, run_id)
            seq_tag = f" [Locked to Carousel: {job.sequence_id}]" if job.sequence_id else ""
            self.log.info("JOB_PROGRESS id=%s stage=browser_ready (chat session images=%d/%d%s)",
                         job.job_id, provider.images_in_chat, self.config.max_images_per_chat, seq_tag)
            self.store.transition(job.job_id, JobStatus.SESSION_VALID, run_id)
            self.store.transition(job.job_id, JobStatus.COMPOSER_READY, run_id)
            snippet = job.visual_prompt[:90].replace('\n', ' ').strip()
            self.log.info("JOB_PROGRESS id=%s stage=submitting_prompt prompt='%s...'", job.job_id, snippet)
            baseline = provider.submit(job)
            self._check_deadline(started)
            self.store.transition(job.job_id, JobStatus.PROMPT_SUBMITTED, run_id)
            self.store.transition(job.job_id, JobStatus.GENERATION_WAITING, run_id)
            self.log.info("JOB_PROGRESS id=%s stage=waiting_for_generation (this may take 15-45 seconds...)", job.job_id)
            self._last_lease_renewal = 0.0
            image = provider.wait_for_image(
                baseline, lambda: (self._heartbeat(job.job_id, worker_id, claim_token=claim_token), self._check_deadline(started))
            )
            self.log.info("JOB_PROGRESS id=%s stage=image_detected", job.job_id)
            self.store.transition(job.job_id, JobStatus.IMAGE_DETECTED, run_id)
            self.store.transition(job.job_id, JobStatus.IMAGE_DOWNLOADING, run_id)
            self.log.info("JOB_PROGRESS id=%s stage=downloading_high_res_image", job.job_id)
            temporary, method = self.acquisition.acquire(provider.page, image.locator, job.job_id, job.prompt_hash)
            self._check_deadline(started)
            self.store.transition(job.job_id, JobStatus.IMAGE_VALIDATING, run_id)
            self.log.info("JOB_PROGRESS id=%s stage=validating_download (checking aspect ratio and resolution)", job.job_id)
            try:
                metadata = validate_artifact(temporary, job.requested_aspect_ratio, self.config, method)
                final = self.acquisition.promote(temporary, job.job_id, job.prompt_hash, metadata.extension)
            except ArtifactValidationError as exc:
                if "aspect ratio" in str(exc).lower():
                    # Non-destructive Canvas Adaptation: stage raw source image first
                    source_path = self.artifact_store.stage_source_artifact(temporary, job.job_id, job.prompt_hash)
                    record = self.canvas_adapter.adapt(
                        source_path=source_path,
                        job_id=job.job_id,
                        prompt_hash=job.prompt_hash,
                        requested_ratio_str=job.requested_aspect_ratio,
                        strategy=CanvasStrategy.PAD_BLURRED,
                        acquisition_method=method,
                    )
                    final = record.derived_path
                    metadata = ArtifactMetadata(
                        path=final,
                        extension=final.suffix,
                        mime_type="image/png",
                        byte_size=record.byte_size,
                        width=record.derived_width or 1024,
                        height=record.derived_height or 1280,
                        aspect_ratio=record.derived_ratio or 0.8,
                        sha256=record.sha256,
                        acquisition_method=method,
                    )
                    self.log.info("CANVAS_ADAPTED id=%s transformation=%s source_ratio=%.4f target_ratio=%.4f",
                                  job.job_id, record.transformation, record.source_ratio, record.derived_ratio)
                else:
                    self.acquisition.quarantine(temporary, str(exc))
                    raise

            # Visual Quality Evaluation (Tier 2)
            if self.config.enable_visual_quality_check:
                evaluator = VisualQualityEvaluator(warn_threshold=self.config.quality_warn_threshold)
                q_report = evaluator.evaluate(final, job.job_id, job.requested_aspect_ratio)
                self.store.record_quality_report(q_report)
                if self.config.min_quality_score > 0.0 and q_report.overall_score < self.config.min_quality_score:
                    raise ArtifactValidationError(
                        f"Visual quality overall score ({q_report.overall_score:.2f}) below minimum threshold ({self.config.min_quality_score:.2f})"
                    )

            metadata = metadata.__class__(path=final, extension=metadata.extension, mime_type=metadata.mime_type,
                                          byte_size=metadata.byte_size, width=metadata.width, height=metadata.height,
                                          aspect_ratio=metadata.aspect_ratio, sha256=metadata.sha256,
                                          acquisition_method=metadata.acquisition_method)
            try:
                sidecar_path = final.with_suffix(".json")
                sidecar_data = {
                    "job_id": job.job_id,
                    "source_type": job.source_type,
                    "source_file": job.source_file,
                    "visual_prompt": job.visual_prompt,
                    "negative_prompt": job.negative_prompt,
                    "final_prompt": job.final_prompt,
                    "requested_aspect_ratio": job.requested_aspect_ratio,
                    "image_file": final.name,
                    "width": metadata.width,
                    "height": metadata.height,
                    "byte_size": metadata.byte_size,
                    "sha256": metadata.sha256,
                    "generated_at": time.time()
                }
                sidecar_path.write_text(json.dumps(sidecar_data, indent=2, ensure_ascii=False), encoding="utf-8")
            except (OSError, TypeError, ValueError) as _exc:
                log.debug("Ignored error: %r", _exc)
            self.store.complete_with_artifact(job.job_id, metadata, run_id, claim_token=claim_token, worker_id=worker_id)

            # Perceptual Duplicate Detection (Tier 2)
            if self.config.enable_perceptual_dedup:
                dedup = PerceptualDuplicateDetector(self.store.conn, max_distance=self.config.perceptual_hash_distance)
                dedup.check_and_store(final, job.job_id)

            # Storage Classification (Tier 3)
            storage_mgr = StorageManager(self.store.conn, self.config)
            storage_mgr.classify(final, StorageClass.FINAL, job.job_id)

            # Publishing Pipeline (Tier 3)
            publisher = PublishingPipeline(self.store.conn, self.config.output_dir)
            publisher.publish(job.job_id, final, destination=self.config.default_publish_destination)

            self.failure_budget.success()
            provider.record_image_success()
            self.log.info("JOB_COMPLETED id=%s path=%s (chat_images=%d/%d)", job.job_id, final,
                          provider.images_in_chat, self.config.max_images_per_chat)
            if self.config.inter_prompt_delay_seconds > 0:
                self.log.info("INTER_PROMPT_DELAY seconds=%.1f", self.config.inter_prompt_delay_seconds)
                time.sleep(self.config.inter_prompt_delay_seconds)
            return provider
        except StopRequested:
            raise
        except Exception as exc:  # noqa: BLE001
            from .recovery import EngineFailure, RateLimitExceeded
            from .selectors import SelectorNotFound
            if isinstance(exc, RateLimitExceeded):
                code = "RATE_LIMITED"
                # Never fail job or burn attempts on third-party platform quotas.
                self.store.mark_requeued(job.job_id, run_id, code, str(exc))
                self.store.release_claim(job.job_id, JobStatus.QUEUED.value, error_code=code, error=str(exc), claim_token=claim_token, worker_id=worker_id)
                cooldown_sec = self._extract_rate_limit_cooldown(provider.page)
                self.log.warning("[QUOTA PAUSED] Rate limit encountered. Sleeping for %.0fs (~%.1f mins) before retry...", cooldown_sec, cooldown_sec / 60.0)
                slept = 0.0
                while slept < cooldown_sec:
                    remaining = cooldown_sec - slept
                    if int(slept) % 120 == 0:
                        self.log.info("[QUOTA PAUSED] Resuming in %.0fs (~%.1f mins)...", remaining, remaining / 60.0)
                    time.sleep(min(30.0, remaining))
                    slept += min(30.0, remaining)
                provider = self._recover_browser(browser, provider, 1, code)
                return provider

            if isinstance(exc, (EngineFailure, SelectorNotFound, TimeoutError)):
                provider.reset_chat_counter()
            code, retryable = classify(exc)
            if isinstance(exc, ArtifactValidationError):
                code, retryable = "INVALID_IMAGE", True
            if isinstance(exc, AuthenticationRequired):
                target = JobStatus.AUTH_REQUIRED
            elif isinstance(exc, UiIncompatible):
                target = JobStatus.UI_INCOMPATIBLE
            elif isinstance(exc, (ValueError, InvalidInput)):
                target = JobStatus.FAILED; retryable = False; code = "INVALID_INPUT"
            else:
                target = JobStatus.FAILED

            healing_count = int(row["healing_attempt_count"] or 0) if "healing_attempt_count" in row else 0
            if isinstance(exc, (GenerationTimeout, UiIncompatible)) and self.healer.can_heal(healing_count):
                heal_res = self.healer.adapt_prompt(job.final_prompt, failure_code=code, attempt_number=healing_count + 1)
                self.store.record_healing_event(job.job_id, run_id, heal_res.original_prompt,
                                                heal_res.healed_prompt, heal_res.healing_reason,
                                                heal_res.applied_rules, heal_res.attempt_number)
                self.log.warning("JOB_AUTO_HEALED id=%s strategy=%s attempt=%d rules=%s",
                                 job.job_id, heal_res.strategy, heal_res.attempt_number, heal_res.applied_rules)
            elif healing_count >= self.healer.max_healing_attempts and target == JobStatus.FAILED:
                target = JobStatus.FAILED_NEEDS_REVIEW
                retryable = False

            try:
                self.store.transition(job.job_id, target, run_id, error_code=code, error=str(exc), retryable=retryable)
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)
            self.store.release_claim(job.job_id, target.value, error_code=code, error=str(exc), claim_token=claim_token, worker_id=worker_id)
            write_diagnostic(self.config.failed_dir, run_id=run_id, job_id=job.job_id,
                             stage=job.status.value, exception=exc, page=provider.page)
            pause = self.failure_budget.record(code)
            if retryable and not pause and int(row["attempt_count"]) < self.config.max_attempts:
                self.store.mark_requeued(job.job_id, run_id, code, str(exc))
                provider = self._recover_browser(browser, provider, int(row["attempt_count"]), code)
                delay = max(retry_delay(int(row["attempt_count"])), self.config.inter_prompt_delay_seconds)
                self.log.warning("JOB_REQUEUED id=%s code=%s delay=%.1fs", job.job_id, code, delay)
                time.sleep(delay)
            if pause or target == JobStatus.AUTH_REQUIRED or (target == JobStatus.UI_INCOMPATIBLE and int(row["attempt_count"]) >= self.config.max_attempts):
                raise StopRequested(f"Engine paused due to {code}")
            return provider

    def _extract_rate_limit_cooldown(self, page: Any) -> float:
        """Extracts seconds until quota reset from ChatGPT page text, or returns 15m default."""
        import datetime
        import re
        try:
            text = page.evaluate("""() => {
                const msgs = Array.from(document.querySelectorAll('article, [data-message-author-role="assistant"], div[class*="text-red"]'));
                return msgs.map(m => m.innerText).filter(t => t.toLowerCase().includes('limit') || t.toLowerCase().includes('resets')).join(' ');
            }""")
            if text:
                m = re.search(r'resets?\s+(?:at\s+)?(\d{1,2}):(\d{2})\s*(AM|PM)?', text, re.IGNORECASE)
                if m:
                    hour = int(m.group(1))
                    minute = int(m.group(2))
                    meridiem = (m.group(3) or "").upper()
                    now = datetime.datetime.now()
                    if meridiem == "PM" and hour < 12:
                        hour += 12
                    elif meridiem == "AM" and hour == 12:
                        hour = 0
                    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
                    if target < now:
                        target += datetime.timedelta(days=1)
                    wait_sec = (target - now).total_seconds() + 60
                    if 0 < wait_sec < 86400:
                        return wait_sec
                m_h = re.search(r'in\s+(\d+)\s+hour', text, re.IGNORECASE)
                if m_h:
                    return float(m_h.group(1)) * 3600 + 60
                m_m = re.search(r'in\s+(\d+)\s+minute', text, re.IGNORECASE)
                if m_m:
                    return float(m_m.group(1)) * 60 + 30
        except Exception as exc:  # noqa: BLE001
            self.log.debug("COOLDOWN_EXTRACTION_FAILED error=%r", exc)
        return 900.0

    def run(self, *, sources: list[str], count: int | None, job_id: str | None, retry_failed: bool,
            duplicate_policy: str, safe: bool, deity: str | None = None, campaign_id: str | None = None,
            worker_id_override: str | None = None, profile_dir_override: Path | None = None) -> dict[str, Any]:
        import dataclasses
        loads, prepared = self.prepare(sources)
        run_id = self.store.create_run("safe" if safe else "generate", "1.1.0")
        worker_id = worker_id_override or f"local-{run_id}"
        effective_config = (
            dataclasses.replace(self.config, custom_profile_dir=profile_dir_override)
            if profile_dir_override
            else self.config
        )
        browser = BrowserController(effective_config, worker_id=worker_id_override)
        status = "COMPLETED"
        processed = 0

        # Tier 3 Campaign & Priority Queue setup
        from .tier3.campaign_manager import CampaignManager
        cm = CampaignManager(self.store.conn)
        bc = BatchController(self.store.conn)
        pq = PriorityQueueManager(self.store, cm, guard_every_n=self.config.starvation_guard_every_n)

        if campaign_id and bc.is_paused(campaign_id):
            self.log.warning("RUN_ABORTED campaign=%s is currently PAUSED", campaign_id)
            return {"run_id": run_id, "status": "PAUSED", "processed": 0, "prepared": prepared}

        try:
            # If a worker_id_override is set, open a new TAB in the shared
            # browser instead of launching a whole new Chrome window.
            if worker_id_override or self.config.cdp_port:
                page = browser.start_shared()
            else:
                page = browser.start()
            provider = self._provider(page)
            probe = provider.preflight()
            self.store.event(run_id, None, "UI_PREFLIGHT_PASSED", probe)
            limit = 1 if safe else count
            while limit is None or processed < limit:
                if campaign_id:
                    row = pq.claim_next_prioritised(
                        worker_id, run_id, campaign_id=campaign_id,
                        source_types=None if "all" in sources else sources,
                        retry_failed=retry_failed, deity=deity
                    )
                else:
                    row = self.store.claim_next(worker_id, run_id, job_id=job_id, source_types=None if "all" in sources else sources,
                                                retry_failed=retry_failed, deity=deity)
                if row is None:
                    break
                provider = self._execute_job(row, browser, provider, run_id, worker_id, duplicate_policy)
                processed += 1
                if job_id:
                    break
        except (KeyboardInterrupt, StopRequested) as exc:
            status = "INTERRUPTED" if isinstance(exc, KeyboardInterrupt) else "PAUSED"
            self.log.warning("RUN_STOPPED reason=%s", exc)
        except Exception:
            status = "FAILED"
            self.log.exception("RUN_FAILED")
        finally:
            browser.close()
            report = self.store.run_report(run_id)
            report.update({"prepared": prepared, "processed": processed, "sources": [str(x.snapshot.source_path) for x in loads]})
            report_path = self.config.runs_dir / run_id / "report.json"
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            self.store.finish_run(run_id, status, report_path)
        return {"run_id": run_id, "status": status, "processed": processed, "prepared": prepared}
