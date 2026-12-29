"""
Instagram Posts AI Studio - Non-Destructive Canvas Adapter
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from PIL import Image, ImageFilter

from .artifacts import ArtifactRecord, ArtifactStore
from .formats import FormatResolver


class CanvasStrategy(StrEnum):
    PAD_BLURRED = "PAD_BLURRED"
    SMART_CROP = "SMART_CROP"
    PAD_GRADIENT = "PAD_GRADIENT"
    PAD_SOLID = "PAD_SOLID"


class CanvasAdapter:
    """
    Adapts source artifacts to exact requested output aspect ratios non-destructively.
    Preserves raw source artifact intact and generates a formatted derived artifact.
    """

    def __init__(self, artifact_store: ArtifactStore):
        self.artifact_store = artifact_store

    def adapt(
        self,
        source_path: Path,
        job_id: str,
        prompt_hash: str,
        requested_ratio_str: str,
        strategy: CanvasStrategy = CanvasStrategy.PAD_BLURRED,
        acquisition_method: str = "DIRECT_ASSET",
    ) -> ArtifactRecord:
        """
        Processes source image file, applies requested canvas strategy if ratios differ,
        stages derived artifact, and writes companion sidecar metadata.
        """
        # Resolve target spec
        spec = FormatResolver.resolve(aspect_ratio=requested_ratio_str)
        target_w, target_h = spec.target_dimensions

        with Image.open(source_path) as img:
            img = img.convert("RGB")
            src_w, src_h = img.size
            src_ratio = src_w / src_h
            target_ratio = target_w / target_h

            # Check if ratios already match within tolerance (tolerance 5%)
            if abs(src_ratio - target_ratio) / target_ratio <= spec.tolerance:
                # Native match: derived image is identical to source
                derived_img = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
                transformation = "VALID_NATIVE"
            else:
                transformation = str(strategy)
                if strategy == CanvasStrategy.PAD_BLURRED:
                    derived_img = self._pad_blurred(img, target_w, target_h)
                elif strategy == CanvasStrategy.SMART_CROP:
                    derived_img = self._smart_crop(img, target_w, target_h)
                else:
                    derived_img = self._pad_solid(img, target_w, target_h)

            # Stage derived artifact atomically
            temp_derived = source_path.parent / f".temp_derived_{job_id}_{prompt_hash[:8]}.png"
            derived_img.save(temp_derived, format="PNG", quality=95)

            derived_path = self.artifact_store.stage_derived_artifact(temp_derived, job_id, prompt_hash, ".png")
            sha = self.artifact_store.compute_sha256(derived_path)

            record = ArtifactRecord(
                job_id=job_id,
                prompt_hash=prompt_hash,
                source_path=source_path,
                source_width=src_w,
                source_height=src_h,
                source_ratio=src_ratio,
                derived_path=derived_path,
                derived_width=target_w,
                derived_height=target_h,
                derived_ratio=target_ratio,
                transformation=transformation,
                acquisition_method=acquisition_method,
                byte_size=derived_path.stat().st_size,
                sha256=sha,
            )

            self.artifact_store.write_sidecar_metadata(record)
            return record

    @staticmethod
    def _pad_blurred(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
        """Centers original image over a soft, blurred, ambient backdrop generated from itself."""
        bg = img.resize((target_w, target_h), Image.Resampling.BILINEAR)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=40))

        # Scale image to fit inside target bounds without cropping
        img_ratio = img.width / img.height
        target_ratio = target_w / target_h

        if img_ratio > target_ratio:
            new_w = target_w
            new_h = int(target_w / img_ratio)
        else:
            new_h = target_h
            new_w = int(target_h * img_ratio)

        scaled = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
        offset_x = (target_w - new_w) // 2
        offset_y = (target_h - new_h) // 2

        bg.paste(scaled, (offset_x, offset_y))
        return bg

    @staticmethod
    def _pad_solid(img: Image.Image, target_w: int, target_h: int, color: tuple[int, int, int] = (15, 15, 20)) -> Image.Image:
        """Centers original image over a solid dark studio canvas."""
        bg = Image.new("RGB", (target_w, target_h), color)
        img_ratio = img.width / img.height
        target_ratio = target_w / target_h

        if img_ratio > target_ratio:
            new_w = target_w
            new_h = int(target_w / img_ratio)
        else:
            new_h = target_h
            new_w = int(target_h * img_ratio)

        scaled = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
        offset_x = (target_w - new_w) // 2
        offset_y = (target_h - new_h) // 2

        bg.paste(scaled, (offset_x, offset_y))
        return bg

    @staticmethod
    def _smart_crop(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
        """Crops image centered on upper-middle focal point (protecting deity face/crown)."""
        src_w, src_h = img.size
        target_ratio = target_w / target_h

        if (src_w / src_h) > target_ratio:
            # Crop horizontally
            crop_w = int(src_h * target_ratio)
            crop_h = src_h
            left = (src_w - crop_w) // 2
            top = 0
        else:
            # Crop vertically (preserve top deity crown/head)
            crop_w = src_w
            crop_h = int(src_w / target_ratio)
            left = 0
            top = int((src_h - crop_h) * 0.25)  # 25% top bias keeps head & crown centered

        right = left + crop_w
        bottom = top + crop_h
        cropped = img.crop((left, top, right, bottom))
        return cropped.resize((target_w, target_h), Image.Resampling.LANCZOS)
