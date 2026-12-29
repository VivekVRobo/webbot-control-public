"""
ChatGPT Full-Capability Engine — Production File Upload Manager

Uploads files and images to ChatGPT with multi-strategy upload,
progress monitoring, format validation, and upload confirmation.
"""

from __future__ import annotations

import logging
import mimetypes
import time
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from .selectors import ChatGPTSelectors

log = logging.getLogger(__name__)


class UploadStatus(StrEnum):
    PENDING = "PENDING"
    UPLOADING = "UPLOADING"
    PROCESSING = "PROCESSING"
    READY = "READY"
    FAILED = "FAILED"
    REJECTED = "REJECTED"


@dataclass
class UploadResult:
    """Result of a file upload operation."""
    success: bool
    file_path: str
    file_name: str
    file_size: int
    mime_type: str
    status: UploadStatus
    strategy: str = ""
    error: str = ""
    processing_time_seconds: float = 0.0


@dataclass
class BatchUploadResult:
    """Result of uploading multiple files."""
    total: int
    succeeded: int
    failed: int
    results: list[UploadResult]

    @property
    def all_success(self) -> bool:
        return self.succeeded == self.total


# Supported file types ChatGPT accepts
SUPPORTED_EXTENSIONS: set[str] = {
    # Images
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg",
    # Documents
    ".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx",
    ".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".html",
    ".rtf", ".odt", ".ods", ".odp",
    # Code
    ".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".c", ".cpp",
    ".cs", ".go", ".rs", ".rb", ".php", ".swift", ".kt",
    ".r", ".m", ".h", ".hpp", ".css", ".scss", ".less",
    ".sql", ".sh", ".bash", ".ps1", ".bat", ".yaml", ".yml",
    ".toml", ".ini", ".cfg", ".conf", ".env",
    # Archives
    ".zip", ".tar", ".gz", ".7z",
    # Data
    ".parquet", ".feather", ".hdf5",
}

MAX_FILE_SIZE_BYTES = 512 * 1024 * 1024  # 512 MB


class FileUploadManager:
    """
    Production-grade file upload manager for ChatGPT.

    Features:
    - Single and batch file upload
    - Multi-strategy upload (hidden input, drag-drop, button click)
    - Upload progress monitoring via DOM observation
    - File type validation before upload
    - File size validation
    - Upload confirmation verification
    - Retry logic with backoff
    - Image upload with optional prompt attachment
    """

    def __init__(self, page: Any, selectors: ChatGPTSelectors):
        self.page = page
        self.selectors = selectors
        self.log = logging.getLogger("chatgpt.engine.file_upload")

    # ═══════════════════════════════════════════════════════════════════════
    # Validation
    # ═══════════════════════════════════════════════════════════════════════

    def validate_file(self, file_path: Path) -> tuple[bool, str]:
        """Validates a file is suitable for upload to ChatGPT."""
        if not file_path.exists():
            return False, f"File not found: {file_path}"

        if not file_path.is_file():
            return False, f"Not a file: {file_path}"

        size = file_path.stat().st_size
        if size == 0:
            return False, "File is empty"

        if size > MAX_FILE_SIZE_BYTES:
            return False, f"File too large: {size / (1024*1024):.1f} MB (max {MAX_FILE_SIZE_BYTES / (1024*1024):.0f} MB)"

        ext = file_path.suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            return False, f"Unsupported file type: {ext}"

        return True, "OK"

    # ═══════════════════════════════════════════════════════════════════════
    # Single File Upload
    # ═══════════════════════════════════════════════════════════════════════

    def upload_file(
        self,
        file_path: str | Path,
        max_retries: int = 3,
        wait_for_processing: bool = True,
        processing_timeout: float = 120.0,
    ) -> UploadResult:
        """
        Uploads a single file to ChatGPT.

        Multi-strategy approach:
        1. Hidden file input injection (most reliable)
        2. Native Playwright file chooser
        3. Button click + file dialog

        Args:
            file_path: Path to the file to upload
            max_retries: Maximum upload attempts
            wait_for_processing: Whether to wait for ChatGPT to process the file
            processing_timeout: Max seconds to wait for processing

        Returns:
            UploadResult with success/failure details
        """
        path = Path(file_path).resolve()
        start_time = time.monotonic()

        # Validate
        valid, msg = self.validate_file(path)
        if not valid:
            return UploadResult(
                success=False, file_path=str(path), file_name=path.name,
                file_size=0, mime_type="", status=UploadStatus.REJECTED,
                error=msg,
            )

        file_size = path.stat().st_size
        mime_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"

        for attempt in range(1, max_retries + 1):
            try:
                self.log.info("FILE_UPLOAD_ATTEMPT attempt=%d file='%s' size=%d",
                              attempt, path.name, file_size)

                strategy = self._execute_upload(path)

                if wait_for_processing:
                    self._wait_for_processing(path.name, processing_timeout)

                elapsed = time.monotonic() - start_time
                self.log.info("FILE_UPLOAD_SUCCESS file='%s' strategy=%s time=%.1fs",
                              path.name, strategy, elapsed)

                return UploadResult(
                    success=True, file_path=str(path), file_name=path.name,
                    file_size=file_size, mime_type=mime_type,
                    status=UploadStatus.READY, strategy=strategy,
                    processing_time_seconds=elapsed,
                )

            except Exception as exc:  # noqa: BLE001
                self.log.warning("FILE_UPLOAD_FAILED attempt=%d error=%r", attempt, exc)
                time.sleep(1.0 * attempt)

        elapsed = time.monotonic() - start_time
        return UploadResult(
            success=False, file_path=str(path), file_name=path.name,
            file_size=file_size, mime_type=mime_type,
            status=UploadStatus.FAILED,
            error=f"Upload failed after {max_retries} attempts",
            processing_time_seconds=elapsed,
        )

    # ═══════════════════════════════════════════════════════════════════════
    # Batch Upload
    # ═══════════════════════════════════════════════════════════════════════

    def upload_files(
        self,
        file_paths: Sequence[str | Path],
        max_retries: int = 3,
        inter_upload_delay: float = 2.0,
    ) -> BatchUploadResult:
        """
        Uploads multiple files to ChatGPT sequentially.

        Args:
            file_paths: List of file paths to upload
            max_retries: Max retries per file
            inter_upload_delay: Delay between uploads (seconds)

        Returns:
            BatchUploadResult with per-file results
        """
        results: list[UploadResult] = []
        succeeded = 0
        failed = 0

        for i, fp in enumerate(file_paths):
            self.log.info("BATCH_UPLOAD progress=%d/%d file='%s'", i + 1, len(file_paths), fp)

            result = self.upload_file(fp, max_retries=max_retries)
            results.append(result)

            if result.success:
                succeeded += 1
            else:
                failed += 1

            if i < len(file_paths) - 1:
                time.sleep(inter_upload_delay)

        return BatchUploadResult(
            total=len(file_paths),
            succeeded=succeeded,
            failed=failed,
            results=results,
        )

    # ═══════════════════════════════════════════════════════════════════════
    # Image Upload with Prompt
    # ═══════════════════════════════════════════════════════════════════════

    def upload_image_with_prompt(
        self,
        image_path: str | Path,
        prompt: str,
        max_retries: int = 3,
    ) -> UploadResult:
        """
        Uploads an image and attaches a text prompt in a single submission.

        This is for vision/image analysis use cases where you want ChatGPT
        to analyze or describe an uploaded image.
        """
        path = Path(image_path).resolve()

        # Validate it's an image
        valid_extensions = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
        if path.suffix.lower() not in valid_extensions:
            return UploadResult(
                success=False, file_path=str(path), file_name=path.name,
                file_size=0, mime_type="", status=UploadStatus.REJECTED,
                error=f"Not an image file: {path.suffix}",
            )

        # Upload the image first
        result = self.upload_file(path, max_retries=max_retries, wait_for_processing=True)

        if not result.success:
            return result

        # Now type the prompt into the composer
        try:
            composer = self.selectors.composer(self.page)
            composer.locator.fill(prompt)
            time.sleep(1.0)
        except Exception as exc:  # noqa: BLE001
            self.log.warning("IMAGE_PROMPT_ENTRY_ERROR error=%r", exc)

        return result

    # ═══════════════════════════════════════════════════════════════════════
    # Internal Upload Strategies
    # ═══════════════════════════════════════════════════════════════════════

    def _execute_upload(self, path: Path) -> str:
        """Executes file upload using cascading strategy ladder."""

        # Strategy 1: Hidden file input (most reliable, works even when button is obscured)
        try:
            file_input = self.selectors.file_input(self.page)
            if file_input:
                file_input.locator.set_input_files(str(path))
                time.sleep(1.0)
                self.log.debug("UPLOAD_STRATEGY=hidden_input file='%s'", path.name)
                return "hidden_input"
        except Exception as exc:  # noqa: BLE001
            self.log.debug("STRATEGY_HIDDEN_INPUT_FAILED error=%r", exc)

        # Strategy 2: Expose all hidden file inputs and use the first one
        try:
            # ChatGPT may have multiple hidden file inputs
            inputs = self.page.locator('input[type="file"]')
            count = inputs.count()
            for i in range(count):
                try:
                    inputs.nth(i).set_input_files(str(path))
                    time.sleep(1.0)
                    self.log.debug("UPLOAD_STRATEGY=input_scan index=%d", i)
                    return f"input_scan_{i}"
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Skipping item after error: %r", _exc)
                    continue
        except Exception as exc:  # noqa: BLE001
            self.log.debug("STRATEGY_INPUT_SCAN_FAILED error=%r", exc)

        # Strategy 3: File chooser dialog via button click
        try:
            upload_btn = self.selectors.file_upload_button(self.page)
            if upload_btn:
                with self.page.expect_file_chooser(timeout=5000) as fc_info:
                    upload_btn.locator.click()
                file_chooser = fc_info.value
                file_chooser.set_files(str(path))
                time.sleep(1.0)
                self.log.debug("UPLOAD_STRATEGY=file_chooser file='%s'", path.name)
                return "file_chooser"
        except Exception as exc:  # noqa: BLE001
            self.log.debug("STRATEGY_FILE_CHOOSER_FAILED error=%r", exc)

        # Strategy 4: Drag and drop simulation
        try:
            composer = self.selectors.composer(self.page)
            if composer:
                # Read file content for drop
                file_data = path.read_bytes()
                mime = mimetypes.guess_type(str(path))[0] or "application/octet-stream"

                # Execute drag-drop via JavaScript
                self.page.evaluate("""([fileName, mimeType, fileData, selector]) => {
                    const el = document.querySelector(selector);
                    if (!el) throw new Error('Drop target not found');

                    const byteArray = new Uint8Array(fileData);
                    const file = new File([byteArray], fileName, { type: mimeType });

                    const dataTransfer = new DataTransfer();
                    dataTransfer.items.add(file);

                    const dropEvent = new DragEvent('drop', {
                        bubbles: true, cancelable: true, dataTransfer
                    });
                    el.dispatchEvent(new DragEvent('dragover', {
                        bubbles: true, cancelable: true, dataTransfer
                    }));
                    el.dispatchEvent(dropEvent);
                }""", [path.name, mime, list(file_data[:10*1024*1024]),
                       self.selectors.composer_candidates[0][1]])
                time.sleep(1.5)
                self.log.debug("UPLOAD_STRATEGY=drag_drop file='%s'", path.name)
                return "drag_drop"
        except Exception as exc:  # noqa: BLE001
            self.log.debug("STRATEGY_DRAG_DROP_FAILED error=%r", exc)

        raise RuntimeError(f"All upload strategies exhausted for {path.name}")

    def _wait_for_processing(self, file_name: str, timeout: float = 120.0) -> None:
        """Waits for ChatGPT to finish processing an uploaded file."""
        deadline = time.monotonic() + timeout
        self.log.debug("WAITING_FOR_PROCESSING file='%s' timeout=%.0fs", file_name, timeout)

        while time.monotonic() < deadline:
            try:
                status_token = self.page.evaluate(
                    """(fname) => {
                        const text = (document.body ? document.body.innerText : '').toLowerCase();
                        if (text.includes('upload failed') || text.includes('error uploading')) return 'ERROR';
                        if (text.includes('processing') || text.includes('uploading') || text.includes('analyzing')) return 'PROCESSING';
                        const hasAttachment = Boolean(
                            document.querySelector('[class*="attachment"], [class*="file-chip"], [data-testid*="attachment"]')
                            || (fname && text.includes(fname.toLowerCase()))
                        );
                        if (hasAttachment) return 'READY';
                        const hasComposer = Boolean(document.querySelector('#prompt-textarea, [data-testid="prompt-textarea"], div[contenteditable="true"], textarea'));
                        return hasComposer ? 'COMPOSER_READY' : 'IDLE';
                    }""",
                    file_name,
                )

                if status_token == "PROCESSING":
                    time.sleep(1.0)
                    continue

                if status_token == "ERROR":
                    raise RuntimeError(f"ChatGPT reported upload failure for {file_name}")

                if status_token == "READY":
                    self.log.debug("FILE_PROCESSING_COMPLETE file='%s'", file_name)
                    return

                if status_token == "COMPOSER_READY":
                    time.sleep(2.0)  # Grace period
                    return

            except RuntimeError:
                raise
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)

            time.sleep(1.0)

        self.log.warning("FILE_PROCESSING_TIMEOUT file='%s'", file_name)
