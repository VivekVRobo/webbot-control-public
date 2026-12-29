"""
Instagram Posts AI Studio — Tier 2: Visual Quality Evaluator

Pure Pillow-based image quality metrics. No ML model required.
Runs on every validated artifact after acquisition, before marking SUCCESS.

Scores (each 0.0–1.0):
  technical_score   — File decodes cleanly, non-zero dimensions, byte size OK
  resolution_score  — Pixel dimensions vs minimum acceptable per format
  sharpness_score   — Laplacian variance (blur/focus detection)
  brightness_score  — Mean luminance in acceptable range (not under/overexposed)
  contrast_score    — Luminance std deviation (low = flat/washed out)
  format_score      — Actual aspect ratio within format spec tolerance
  overall_score     — Configurable weighted mean of all above scores
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image, ImageFilter, UnidentifiedImageError

from chatgpt.models.quality import QualityReport

# ---------------------------------------------------------------------------
# Per-format minimum pixel dimensions
# ---------------------------------------------------------------------------
_MIN_DIMENSIONS: dict[str, tuple[int, int]] = {
    "4:5":   (768, 960),
    "9:16":  (768, 1365),
    "1:1":   (768, 768),
    "16:9":  (1024, 576),
}
_DEFAULT_MIN_DIM: tuple[int, int] = (512, 512)

# Score weights (must sum to 1.0)
_WEIGHTS = {
    "technical":  0.20,
    "resolution": 0.20,
    "sharpness":  0.25,
    "brightness": 0.15,
    "contrast":   0.10,
    "format":     0.10,
}

# Acceptable brightness range (0–255 luminance)
_BRIGHTNESS_MIN = 30.0
_BRIGHTNESS_MAX = 230.0

# Minimum Laplacian variance for a "sharp" image
_SHARPNESS_GOOD_THRESHOLD = 80.0

# Minimum contrast (luminance std dev)
_CONTRAST_GOOD_THRESHOLD = 25.0


# ---------------------------------------------------------------------------
# Evaluator
# ---------------------------------------------------------------------------

class VisualQualityEvaluator:
    """
    Stateless evaluator. Call evaluate() with a path to an artifact.
    Returns QualityReport. Exceptions are caught and result in score=0 + flags.
    """

    def __init__(self, warn_threshold: float = 0.45):
        self.warn_threshold = warn_threshold

    def evaluate(self, artifact_path: Path, job_id: str,
                 requested_ratio: str = "4:5") -> QualityReport:
        """
        Runs all metric scorers and returns a QualityReport.
        Never raises — internal errors set score to 0.0 and add a flag.
        """
        flags: list[str] = []
        evaluated_at = datetime.now(UTC).isoformat()

        # ── Technical integrity ─────────────────────────────────────────────
        technical_score, tech_flags = self._score_technical(artifact_path)
        flags.extend(tech_flags)

        if technical_score < 0.5:
            # Cannot proceed to pixel analysis
            return QualityReport(
                job_id=job_id, artifact_path=str(artifact_path),
                technical_score=technical_score, resolution_score=0.0,
                sharpness_score=0.0, brightness_score=0.0,
                contrast_score=0.0, format_score=0.0,
                overall_score=0.0, flags=flags, evaluated_at=evaluated_at,
            )

        # ── Pixel-level scores ──────────────────────────────────────────────
        try:
            with Image.open(artifact_path) as img:
                img.load()
                gray = img.convert("L")
                width, height = img.size
        except Exception:  # noqa: BLE001
            flags.append("IMAGE_LOAD_ERROR")
            return QualityReport(
                job_id=job_id, artifact_path=str(artifact_path),
                technical_score=0.0, resolution_score=0.0,
                sharpness_score=0.0, brightness_score=0.0,
                contrast_score=0.0, format_score=0.0,
                overall_score=0.0, flags=flags, evaluated_at=evaluated_at,
            )

        resolution_score, res_flags = self._score_resolution(
            width, height, requested_ratio
        )
        flags.extend(res_flags)

        sharpness_score, sharp_flags = self._score_sharpness(gray)
        flags.extend(sharp_flags)

        brightness_score, bright_flags = self._score_brightness(gray)
        flags.extend(bright_flags)

        contrast_score, contrast_flags = self._score_contrast(gray)
        flags.extend(contrast_flags)

        actual_ratio = width / height
        format_score, fmt_flags = self._score_format(actual_ratio, requested_ratio)
        flags.extend(fmt_flags)

        overall_score = (
            technical_score  * _WEIGHTS["technical"] +
            resolution_score * _WEIGHTS["resolution"] +
            sharpness_score  * _WEIGHTS["sharpness"] +
            brightness_score * _WEIGHTS["brightness"] +
            contrast_score   * _WEIGHTS["contrast"] +
            format_score     * _WEIGHTS["format"]
        )
        overall_score = round(min(1.0, max(0.0, overall_score)), 4)

        if overall_score < self.warn_threshold:
            flags.append("LOW_OVERALL_QUALITY")

        return QualityReport(
            job_id=job_id,
            artifact_path=str(artifact_path),
            technical_score=round(technical_score, 4),
            resolution_score=round(resolution_score, 4),
            sharpness_score=round(sharpness_score, 4),
            brightness_score=round(brightness_score, 4),
            contrast_score=round(contrast_score, 4),
            format_score=round(format_score, 4),
            overall_score=overall_score,
            flags=flags,
            evaluated_at=evaluated_at,
        )

    # ── Scorers ─────────────────────────────────────────────────────────────

    @staticmethod
    def _score_technical(path: Path) -> tuple[float, list[str]]:
        """Verify file exists, is non-empty, and decodes cleanly."""
        flags: list[str] = []
        if not path.exists() or not path.is_file():
            return 0.0, ["ARTIFACT_MISSING"]
        if path.stat().st_size < 10_240:
            flags.append("ARTIFACT_TOO_SMALL")
            return 0.3, flags
        try:
            with Image.open(path) as img:
                img.verify()
            with Image.open(path) as img:
                img.load()
                if img.width == 0 or img.height == 0:
                    return 0.0, ["ZERO_DIMENSIONS"]
        except (UnidentifiedImageError, OSError, ValueError):
            return 0.0, ["DECODE_FAILURE"]
        return 1.0, flags

    @staticmethod
    def _score_resolution(width: int, height: int,
                          requested_ratio: str) -> tuple[float, list[str]]:
        """Score based on minimum acceptable pixel dimensions for the format."""
        min_w, min_h = _MIN_DIMENSIONS.get(requested_ratio, _DEFAULT_MIN_DIM)
        flags: list[str] = []
        if width < min_w or height < min_h:
            flags.append("LOW_RESOLUTION")
            # Partial score based on how close we are
            ratio_score = min(width / min_w, height / min_h)
            return round(max(0.0, ratio_score), 4), flags
        return 1.0, flags

    @staticmethod
    def _score_sharpness(gray: Image.Image) -> tuple[float, list[str]]:
        """
        Laplacian variance as sharpness proxy.
        High variance = sharp edges. Low variance = blurry.
        """
        flags: list[str] = []
        try:
            lap = gray.filter(ImageFilter.FIND_EDGES)
            pixels = list(lap.getdata())
            n = len(pixels)
            if n == 0:
                return 0.0, ["SHARPNESS_CALC_ERROR"]
            mean = sum(pixels) / n
            variance = sum((p - mean) ** 2 for p in pixels) / n
            # Map variance to 0–1 using a soft sigmoid
            score = min(1.0, variance / (_SHARPNESS_GOOD_THRESHOLD * 4))
            if variance < _SHARPNESS_GOOD_THRESHOLD:
                flags.append("LOW_SHARPNESS")
            return round(score, 4), flags
        except Exception:  # noqa: BLE001
            return 0.0, ["SHARPNESS_CALC_ERROR"]

    @staticmethod
    def _score_brightness(gray: Image.Image) -> tuple[float, list[str]]:
        """Mean luminance. Score is 1.0 in center of acceptable range."""
        flags: list[str] = []
        try:
            pixels = list(gray.getdata())
            mean = sum(pixels) / len(pixels)
            if mean < _BRIGHTNESS_MIN:
                flags.append("UNDEREXPOSED")
                score = mean / _BRIGHTNESS_MIN
            elif mean > _BRIGHTNESS_MAX:
                flags.append("OVEREXPOSED")
                score = (_BRIGHTNESS_MAX * 2 - mean) / _BRIGHTNESS_MAX
            else:
                # Gaussian-shaped peak at midpoint
                mid = (_BRIGHTNESS_MIN + _BRIGHTNESS_MAX) / 2
                half_range = (_BRIGHTNESS_MAX - _BRIGHTNESS_MIN) / 2
                score = math.exp(-0.5 * ((mean - mid) / half_range) ** 2)
            return round(max(0.0, min(1.0, score)), 4), flags
        except Exception:  # noqa: BLE001
            return 0.5, ["BRIGHTNESS_CALC_ERROR"]

    @staticmethod
    def _score_contrast(gray: Image.Image) -> tuple[float, list[str]]:
        """Luminance standard deviation. Low std dev = flat / washed out."""
        flags: list[str] = []
        try:
            pixels = list(gray.getdata())
            n = len(pixels)
            mean = sum(pixels) / n
            std = math.sqrt(sum((p - mean) ** 2 for p in pixels) / n)
            if std < _CONTRAST_GOOD_THRESHOLD:
                flags.append("LOW_CONTRAST")
            score = min(1.0, std / (_CONTRAST_GOOD_THRESHOLD * 2))
            return round(score, 4), flags
        except Exception:  # noqa: BLE001
            return 0.5, ["CONTRAST_CALC_ERROR"]

    @staticmethod
    def _score_format(actual_ratio: float, requested_ratio: str) -> tuple[float, list[str]]:
        """Score 1.0 if ratio matches spec within tolerance."""
        flags: list[str] = []
        try:
            parts = requested_ratio.split(":")
            expected = float(parts[0]) / float(parts[1])
            if expected <= 0:
                return 0.0, ["INVALID_RATIO_SPEC"]
            error = abs(actual_ratio - expected) / expected
            if error > 0.05:
                flags.append("FORMAT_MISMATCH")
                score = max(0.0, 1.0 - error * 10)
            else:
                score = 1.0
            return round(score, 4), flags
        except Exception:  # noqa: BLE001
            return 0.5, ["FORMAT_CALC_ERROR"]
