"""Universal 4-tier full-resolution media acquisition with atomic .part staging and quarantine."""
from __future__ import annotations

import base64
import logging
import re
from pathlib import Path
from typing import Any

from core.errors import PLAYWRIGHT_IO_ERRORS

log = logging.getLogger("core.media.acquisition")


class MediaAcquisitionError(RuntimeError):
    """Raised when all 4 media capture tiers fail for an element."""


def safe_stem(item_id: str, content_hash: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]+", "_", item_id) + "__" + content_hash[:8]


def _decode_data_url_bytes(data_url: str) -> bytes | None:
    """Strictly decode a base64 data URL (ignoring ASCII whitespace, rejecting corrupt chars)."""
    if "," not in data_url:
        return None
    raw = re.sub(r"\s+", "", data_url.split(",", 1)[1])
    if not raw:
        return None
    try:
        return base64.b64decode(raw, validate=True)
    except ValueError:
        return None


class MediaAcquisitionManager:
    """Acquires original full-resolution images from any webpage without UI overlays.

    Priority:
      1. In-browser ``fetch`` (``blob:``, ``data:``, or ``https:`` — preserves master bytes).
      2. In-browser ``<canvas>`` export at ``naturalWidth x naturalHeight``.
      3. Browser-context network request fetch (reuses session cookies safely).
      4. Sanitized element screenshot fallback (hides overlays, resets border radius).
    """

    def __init__(
        self,
        output_dir: str | Path,
        *,
        quarantine_dir: str | Path | None = None,
        min_bytes: int = 1024,
    ):
        self.output_dir = Path(output_dir)
        self.quarantine_dir = Path(quarantine_dir) if quarantine_dir else (self.output_dir / "quarantine")
        self.min_bytes = int(min_bytes)

    def temporary_path(self, item_id: str, content_hash: str) -> Path:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        return self.output_dir / f".{safe_stem(item_id, content_hash)}.part"

    def acquire(self, page: Any, image_locator: Any, item_id: str, content_hash: str) -> tuple[Path, str]:
        temporary = self.temporary_path(item_id, content_hash)
        temporary.unlink(missing_ok=True)

        img_loc = image_locator
        try:
            tag = image_locator.evaluate("el => el.tagName.toLowerCase()")
            if tag != "img":
                child = image_locator.locator("img").first
                if child.count() > 0:
                    img_loc = child
        except PLAYWRIGHT_IO_ERRORS as exc:
            log.debug("MEDIA_LOC_TAG_PROBE_ERR item=%s error=%r", item_id, exc)

        src = ""
        try:
            src = str(img_loc.get_attribute("src") or "")
        except PLAYWRIGHT_IO_ERRORS as exc:
            log.debug("MEDIA_SRC_PROBE_ERR item=%s error=%r", item_id, exc)

        # Tier 1: In-browser fetch (blob:, data:, or https:)
        if src:
            try:
                body = self._read_src_in_browser(page, src)
                if body and len(body) >= self.min_bytes:
                    temporary.write_bytes(body)
                    log.info("Acquired media (%d bytes) via IN_BROWSER_FETCH for %s", len(body), item_id)
                    return temporary, "DIRECT_ASSET"
            except PLAYWRIGHT_IO_ERRORS as exc:
                log.debug("In-browser fetch failed for %s: %r", item_id, exc)

        # Tier 2: Canvas export at natural dimensions
        try:
            body = self._read_canvas_export(img_loc)
            if body and len(body) >= self.min_bytes:
                temporary.write_bytes(body)
                log.info("Acquired media (%d bytes) via CANVAS_EXPORT for %s", len(body), item_id)
                return temporary, "DIRECT_ASSET"
        except PLAYWRIGHT_IO_ERRORS as exc:
            log.debug("Canvas export failed for %s: %r", item_id, exc)

        # Tier 3: Context network request
        if src and src.startswith(("http://", "https://")):
            try:
                body = self._read_src_network(page, src)
                if body and len(body) >= self.min_bytes:
                    temporary.write_bytes(body)
                    log.info("Acquired media (%d bytes) via NETWORK_REQUEST for %s", len(body), item_id)
                    return temporary, "DIRECT_ASSET"
            except PLAYWRIGHT_IO_ERRORS as exc:
                log.debug("Network request failed for %s: %r", item_id, exc)

        # Tier 4: Sanitized element capture fallback
        try:
            log.warning("Falling back to sanitized capture for %s", item_id)
            self._sanitize_and_capture(page, img_loc, temporary)
            return temporary, "RENDERED_CAPTURE_FALLBACK"
        except PLAYWRIGHT_IO_ERRORS as exc:
            raise MediaAcquisitionError(f"Unable to acquire media for {item_id}: {exc}") from exc

    @staticmethod
    def _read_src_in_browser(page: Any, src: str) -> bytes | None:
        """Fetch image inside browser context (supports blob:, data:, and https:)."""
        if src.startswith("data:"):
            return _decode_data_url_bytes(src)

        result = page.evaluate(
            """async (url) => {
                try {
                    const res = await fetch(url);
                    if (!res.ok) return null;
                    const blob = await res.blob();
                    return new Promise((resolve) => {
                        const reader = new FileReader();
                        reader.onloadend = () => resolve(reader.result);
                        reader.onerror = () => resolve(null);
                        reader.readAsDataURL(blob);
                    });
                } catch (e) {
                    return null;
                }
            }""",
            src,
        )
        if isinstance(result, str):
            return _decode_data_url_bytes(result)
        return None

    @staticmethod
    def _read_canvas_export(img_loc: Any) -> bytes | None:
        """Render <img> onto an offscreen canvas at natural resolution and export PNG."""
        result = img_loc.evaluate(
            """(img) => {
                try {
                    const el = img.tagName.toLowerCase() === 'img' ? img : (img.querySelector('img') || img);
                    const w = el.naturalWidth || el.width;
                    const h = el.naturalHeight || el.height;
                    if (!w || !h) return null;
                    const canvas = document.createElement('canvas');
                    canvas.width = w;
                    canvas.height = h;
                    const ctx = canvas.getContext('2d');
                    ctx.drawImage(el, 0, 0, w, h);
                    return canvas.toDataURL('image/png');
                } catch (e) {
                    return null;
                }
            }"""
        )
        if isinstance(result, str):
            return _decode_data_url_bytes(result)
        return None

    @staticmethod
    def _read_src_network(page: Any, src: str) -> bytes | None:
        response = page.context.request.get(src)
        if response.ok:
            ctype = str(response.headers.get("content-type", ""))
            if ctype.startswith("image/"):
                raw = response.body()
                return bytes(raw) if raw is not None else None
        return None

    @staticmethod
    def _sanitize_and_capture(page: Any, img_loc: Any, target_path: Path) -> None:
        """Hide floating overlays around an image and strip rounded corners before screenshot."""
        try:
            img_loc.scroll_into_view_if_needed(timeout=2000)
        except PLAYWRIGHT_IO_ERRORS as exc:
            log.debug("MEDIA_SCROLL_ERR error=%r", exc)

        img_loc.evaluate(
            """(img) => {
                const parent = img.closest('div');
                if (parent) {
                    parent.querySelectorAll('button, [aria-label*="Edit"], [aria-label*="Share"], [role="button"]').forEach(btn => {
                        btn.style.setProperty('display', 'none', 'important');
                    });
                }
                img.style.setProperty('border-radius', '0px', 'important');
            }"""
        )
        img_loc.screenshot(path=str(target_path), type="png")

    def promote(self, temporary: Path, item_id: str, content_hash: str, extension: str) -> Path:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        final = self.output_dir / f"{safe_stem(item_id, content_hash)}{extension}"
        if final.exists():
            final.unlink(missing_ok=True)
        temporary.replace(final)
        return final

    def quarantine(self, path: Path, reason: str) -> Path:
        self.quarantine_dir.mkdir(parents=True, exist_ok=True)
        safe_reason = re.sub(r"[^a-zA-Z0-9_.-]+", "_", reason.lower())[:40]
        destination = self.quarantine_dir / f"{path.stem}__{safe_reason}{path.suffix or '.bin'}"
        index = 1
        while destination.exists():
            destination = self.quarantine_dir / f"{path.stem}__{safe_reason}_{index}{path.suffix or '.bin'}"
            index += 1
        path.replace(destination)
        return destination
