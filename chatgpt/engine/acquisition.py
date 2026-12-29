from __future__ import annotations

import base64
import logging
import re
from pathlib import Path
from typing import Any

from chatgpt.config import EngineConfig

from .recovery import DownloadFailure

log = logging.getLogger("chatgpt.acquisition")


def safe_stem(job_id: str, prompt_hash: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]+", "_", job_id) + "__" + prompt_hash[:8]


class AcquisitionManager:
    def __init__(self, config: EngineConfig):
        self.config = config

    def temporary_path(self, job_id: str, prompt_hash: str) -> Path:
        return self.config.output_dir / f".{safe_stem(job_id, prompt_hash)}.part"

    def acquire(self, page: Any, image_locator: Any, job_id: str, prompt_hash: str) -> tuple[Path, str]:
        """
        Acquires original full-resolution master generated image without UI overlays or screenshot artifacts.
        
        Extraction Priority:
          1. In-browser fetch of blob: or CDN URL (preserves original full-res master bytes, 2-4MB).
          2. In-browser Canvas export at full naturalWidth x naturalHeight (zero UI overlays).
          3. Network request fetch (for external static asset URLs).
          4. Sanitized element capture (hides all buttons/overlays, strips rounded corners).
        """
        temporary = self.temporary_path(job_id, prompt_hash)
        temporary.unlink(missing_ok=True)

        # Target the actual <img> tag if a container locator was passed
        img_loc = image_locator
        try:
            tag = image_locator.evaluate("el => el.tagName.toLowerCase()")
            if tag != "img":
                child = image_locator.locator("img").first
                if child.count() > 0:
                    img_loc = child
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        src = ""
        try:
            src = img_loc.get_attribute("src") or ""
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        # ── TIER 1: In-Browser Memory Fetch (blob: or https://) ─────────────────
        if src:
            try:
                body = self._read_src_in_browser(page, src)
                if body and len(body) > self.config.min_artifact_bytes:
                    temporary.write_bytes(body)
                    log.info("Acquired master image (%d bytes) via IN_BROWSER_FETCH for %s", len(body), job_id)
                    return temporary, "DIRECT_ASSET"
            except Exception as exc:  # noqa: BLE001
                log.debug("In-browser fetch failed for %s: %s", job_id, exc)

        # ── TIER 2: In-Browser Canvas Export at Natural Dimensions ────────────
        try:
            body = self._read_canvas_export(img_loc)
            if body and len(body) > self.config.min_artifact_bytes:
                temporary.write_bytes(body)
                log.info("Acquired master image (%d bytes) via CANVAS_EXPORT for %s", len(body), job_id)
                return temporary, "DIRECT_ASSET"
        except Exception as exc:  # noqa: BLE001
            log.debug("Canvas export failed for %s: %s", job_id, exc)

        # ── TIER 3: Context Network Request ────────────────────────────────────
        if src and src.startswith(("http://", "https://")):
            try:
                body = self._read_src_network(page, src)
                if body and len(body) > self.config.min_artifact_bytes:
                    temporary.write_bytes(body)
                    log.info("Acquired master image (%d bytes) via NETWORK_REQUEST for %s", len(body), job_id)
                    return temporary, "DIRECT_ASSET"
            except Exception as exc:  # noqa: BLE001
                log.debug("Network request failed for %s: %s", job_id, exc)

        # ── TIER 4: Sanitized Capture (Hides overlays, resets border radius) ──
        try:
            log.warning("Falling back to sanitized capture for %s", job_id)
            self._sanitize_and_capture(page, img_loc, temporary)
            return temporary, "RENDERED_CAPTURE_FALLBACK"
        except Exception as exc:
            raise DownloadFailure(f"Unable to acquire generated image for {job_id}: {exc}") from exc

    @staticmethod
    def _read_src_in_browser(page: Any, src: str) -> bytes | None:
        """Fetch image inside browser context (supports blob:, data:, and https:)."""
        if src.startswith("data:"):
            try:
                return base64.b64decode(src.split(",", 1)[1])
            except Exception:  # noqa: BLE001
                return None

        result = page.evaluate("""async (url) => {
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
        }""", src)

        if isinstance(result, str) and "," in result:
            return base64.b64decode(result.split(",", 1)[1])
        return None

    @staticmethod
    def _read_canvas_export(img_loc: Any) -> bytes | None:
        """Renders <img> onto an in-memory canvas at natural resolution and exports PNG."""
        result = img_loc.evaluate("""(img) => {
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
        }""")

        if isinstance(result, str) and "," in result:
            return base64.b64decode(result.split(",", 1)[1])
        return None

    @staticmethod
    def _read_src_network(page: Any, src: str) -> bytes | None:
        response = page.context.request.get(src)
        if response.ok:
            ctype = response.headers.get("content-type", "")
            if ctype.startswith("image/"):
                return response.body()
        return None

    @staticmethod
    def _sanitize_and_capture(page: Any, img_loc: Any, target_path: Path) -> None:
        """Hides buttons/overlays around image and removes rounded corners before screenshot."""
        # Scroll image completely clear of bottom floating bar
        try:
            img_loc.scroll_into_view_if_needed(timeout=2000)
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        # Temporarily hide all floating UI overlays and badges
        img_loc.evaluate("""(img) => {
            const parent = img.closest('div');
            if (parent) {
                parent.querySelectorAll('button, [aria-label*="Edit"], [aria-label*="Share"], [role="button"]').forEach(btn => {
                    btn.style.setProperty('display', 'none', 'important');
                });
            }
            img.style.setProperty('border-radius', '0px', 'important');
        }""")

        img_loc.screenshot(path=str(target_path), type="png")

    def promote(self, temporary: Path, job_id: str, prompt_hash: str, extension: str) -> Path:
        final = self.config.output_dir / f"{safe_stem(job_id, prompt_hash)}{extension}"
        if final.exists():
            final.unlink(missing_ok=True)
        temporary.replace(final)
        return final

    def quarantine(self, path: Path, reason: str) -> Path:
        safe_reason = re.sub(r"[^a-zA-Z0-9_.-]+", "_", reason.lower())[:40]
        destination = self.config.quarantine_dir / f"{path.stem}__{safe_reason}{path.suffix or '.bin'}"
        index = 1
        while destination.exists():
            destination = self.config.quarantine_dir / f"{path.stem}__{safe_reason}_{index}{path.suffix or '.bin'}"
            index += 1
        path.replace(destination)
        return destination
