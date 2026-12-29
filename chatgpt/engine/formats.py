"""
Instagram Posts AI Studio - Canonical Aspect Ratio & Format System
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import ClassVar

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class AspectRatioSpec:
    name: str
    ratio_str: str
    ratio_value: float
    orientation: str
    framing_tokens: str
    tolerance: float = 0.05
    aliases: tuple[str, ...] = ()

    def is_valid_ratio(self, actual_ratio: float) -> bool:
        """Check if actual aspect ratio is within relative error tolerance."""
        if self.ratio_value <= 0:
            return False
        relative_error = abs(actual_ratio - self.ratio_value) / self.ratio_value
        return relative_error <= self.tolerance

    @property
    def target_dimensions(self) -> tuple[int, int]:
        """Returns standard target pixel dimensions (width, height) for this preset."""
        if self.name == "reels":
            return (1080, 1920)
        if self.name == "square":
            return (1080, 1080)
        if self.name == "wallpaper":
            return (1920, 1080)
        if self.name == "panorama":
            return (2160, 1350)
        # Default for feed (4:5)
        return (1024, 1280)


# Canonical format presets
FORMAT_SPECS: dict[str, AspectRatioSpec] = {
    "feed": AspectRatioSpec(
        name="feed",
        ratio_str="4:5",
        ratio_value=4.0 / 5.0,  # 0.80
        orientation="portrait",
        framing_tokens="vertical portrait framing, balanced 4:5 Instagram feed composition, centered sacred focal point",
        tolerance=0.05,
        aliases=("portrait", "instagram", "4:5", "4/5"),
    ),
    "reels": AspectRatioSpec(
        name="reels",
        ratio_str="9:16",
        ratio_value=9.0 / 16.0,  # 0.5625
        orientation="vertical",
        framing_tokens="tall cinematic vertical full-height 9:16 framing, mobile wallpaper orientation, immersive vertical composition",
        tolerance=0.06,
        aliases=("story", "stories", "shorts", "tiktok", "vertical", "mobile", "9:16", "9/16"),
    ),
    "square": AspectRatioSpec(
        name="square",
        ratio_str="1:1",
        ratio_value=1.0,  # 1.00
        orientation="square",
        framing_tokens="symmetric square composition, iconic centered sacred mandir framing, 1:1 square aspect ratio",
        tolerance=0.03,
        aliases=("post", "box", "1:1", "1/1"),
    ),
    "wallpaper": AspectRatioSpec(
        name="wallpaper",
        ratio_str="16:9",
        ratio_value=16.0 / 9.0,  # 1.7778
        orientation="landscape",
        framing_tokens="cinematic widescreen 16:9 panoramic landscape framing, epic wide desktop wallpaper orientation, expansive cosmic background",
        tolerance=0.05,
        aliases=("landscape", "widescreen", "desktop", "tv", "16:9", "16/9"),
    ),
    "panorama": AspectRatioSpec(
        name="panorama",
        ratio_str="8:5",
        ratio_value=8.0 / 5.0,  # 1.60 (double 4:5 2160x1350)
        orientation="landscape",
        framing_tokens="ultra-wide seamless 8:5 panoramic composition, double 4:5 Instagram canvas framing, continuous horizontal narrative spanning edge-to-edge",
        tolerance=0.10,
        aliases=("panoramic", "split", "8:5", "8/5", "16:10", "16/10"),
    ),
}


class FormatResolver:
    """Resolves and validates user format and aspect ratio parameters."""

    _ALIAS_MAP: ClassVar[dict[str, AspectRatioSpec]] = {}

    @classmethod
    def _build_alias_map(cls) -> None:
        if cls._ALIAS_MAP:
            return
        for spec in FORMAT_SPECS.values():
            cls._ALIAS_MAP[spec.name.lower()] = spec
            for alias in spec.aliases:
                cls._ALIAS_MAP[alias.lower()] = spec

    @classmethod
    def resolve(
        cls,
        format_name: str | None = None,
        aspect_ratio: str | None = None,
        default_format: str = "feed",
    ) -> AspectRatioSpec:
        """
        Resolves format_name and/or aspect_ratio to an AspectRatioSpec.
        Enforces strict pre-generation validation and conflict detection.
        """
        cls._build_alias_map()

        spec_from_format: AspectRatioSpec | None = None
        if format_name:
            key = format_name.strip().lower()
            if key not in cls._ALIAS_MAP:
                valid_options = ", ".join(sorted(FORMAT_SPECS.keys()))
                raise ValueError(f"Invalid format '{format_name}'. Valid format presets: {valid_options}")
            spec_from_format = cls._ALIAS_MAP[key]

        spec_from_ratio: AspectRatioSpec | None = None
        if aspect_ratio:
            ratio_key = aspect_ratio.strip().lower()
            if ratio_key in cls._ALIAS_MAP:
                spec_from_ratio = cls._ALIAS_MAP[ratio_key]
            else:
                # Custom numeric ratio (e.g. "4:7" or "3:4")
                try:
                    parts = ratio_key.replace("/", ":").split(":")
                    if len(parts) == 2:
                        w, h = float(parts[0]), float(parts[1])
                        if w > 0 and h > 0:
                            ratio_val = w / h
                            spec_from_ratio = AspectRatioSpec(
                                name=f"custom_{parts[0]}_{parts[1]}",
                                ratio_str=f"{int(w) if w.is_integer() else w}:{int(h) if h.is_integer() else h}",
                                ratio_value=ratio_val,
                                orientation="portrait" if ratio_val < 1.0 else ("landscape" if ratio_val > 1.0 else "square"),
                                framing_tokens=f"custom {parts[0]}:{parts[1]} aspect ratio composition",
                                tolerance=0.05,
                            )
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Ignored error: %r", _exc)

                if not spec_from_ratio:
                    raise ValueError(f"Invalid aspect ratio '{aspect_ratio}'. Example formats: '4:5', '9:16', '16:9', '1:1'")

        # Conflict Detection: If both supplied, they MUST resolve to equivalent ratios
        if spec_from_format and spec_from_ratio:
            error = abs(spec_from_format.ratio_value - spec_from_ratio.ratio_value) / spec_from_format.ratio_value
            if error > 0.05:
                raise ValueError(
                    f"Conflicting format arguments: --format '{format_name}' resolves to {spec_from_format.ratio_str} "
                    f"({spec_from_format.ratio_value:.3f}), but --aspect-ratio specifies '{aspect_ratio}' "
                    f"({spec_from_ratio.ratio_value:.3f})."
                )
            return spec_from_format

        if spec_from_format:
            return spec_from_format

        if spec_from_ratio:
            return spec_from_ratio

        # Default fallback
        default_key = default_format.strip().lower()
        return cls._ALIAS_MAP.get(default_key, FORMAT_SPECS["feed"])
