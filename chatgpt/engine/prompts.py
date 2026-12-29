from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from chatgpt.config import EngineConfig
from chatgpt.models import ImageJob, SourceSnapshot

log = logging.getLogger(__name__)

EXPECTED_COUNTS = {"post_cards": 13, "generated_batch": (10, 20, 50, 70, 100, 1000), "carousels": 70}


@dataclass(frozen=True)
class SourceLoad:
    snapshot: SourceSnapshot
    jobs: list[ImageJob]
    warning: str | None = None


def _read(path: Path) -> tuple[Any, SourceSnapshot]:
    raw = path.read_bytes()
    data = json.loads(raw.decode("utf-8"))
    stat = path.stat()
    if isinstance(data, dict):
        schema = str(data.get("schema_version") or data.get("version") or "1")
    else:
        schema = "1"
    snapshot = SourceSnapshot("", path.resolve(), hashlib.sha256(raw).hexdigest(), len(raw), stat.st_mtime, schema, 0, 0)
    return data, snapshot


from .formats import FormatResolver


def compose_prompt(visual_prompt: str, negative_prompt: str = "", requested_format: str = "", aspect_ratio: str = "16:9", framing_tokens: str = "") -> str:
    """Composes a rich, elegant, and simple prompt for ChatGPT/DALL-E without clutter or overmessing."""
    import re
    clean = visual_prompt.strip().rstrip(".")
    # Remove any legacy boilerplate blocks if embedded
    for marker in ["\n\nFraming & Composition:", "\n\nNegative constraints:", "\n\nRequired output:", "Framing & Composition:"]:
        if marker in clean:
            clean = clean.split(marker)[0].strip().rstrip(".")

    # Clean out generic buzzwords
    clean = re.sub(r",?\s*\bmasterpiece\b", "", clean, flags=re.IGNORECASE).strip().rstrip(".")
    clean = re.sub(r",?\s*\b8k resolution\b", "", clean, flags=re.IGNORECASE).strip().rstrip(".")

    ratio_clean = aspect_ratio.strip() if aspect_ratio else "16:9"
    # Rich, simple, elegant instruction: high sensory detail + clean commercial aesthetic + aspect ratio
    return f"{clean}. Rich natural textures and lighting, clean luxury commercial composition, aspect ratio {ratio_clean}."


def _job(*, job_id: str, source_type: str, source_file: Path, source_index: int, source_record_id: str,
         visual: str, negative: str = "", ratio: str = "16:9", project_id: str | None = None,
         sequence_id: str | None = None, sequence_index: int | None = None) -> ImageJob:
    if not isinstance(visual, str) or not visual.strip():
        raise ValueError(f"{source_type} record {source_record_id} has no visual prompt")
    negative_clean = str(negative or "").strip()
    spec = FormatResolver.resolve(aspect_ratio=ratio)
    requested_format = f"High-quality image ({spec.ratio_str} {spec.orientation} format)"
    final = compose_prompt(visual, negative_clean, requested_format, spec.ratio_str, spec.framing_tokens)
    return ImageJob(job_id=job_id, source_type=source_type, source_file=str(source_file.resolve()), source_index=source_index,
                    source_record_id=source_record_id, project_id=project_id, sequence_id=sequence_id,
                    sequence_index=sequence_index, visual_prompt=visual.strip(), negative_prompt=negative_clean,
                    requested_format=requested_format, requested_aspect_ratio=spec.ratio_str, final_prompt=final,
                    prompt_hash=hashlib.sha256(final.encode("utf-8")).hexdigest())


def load_source(config: EngineConfig, source_type: str) -> SourceLoad:
    paths = config.source_paths()
    path = paths.get(source_type)
    if not path or not path.exists():
        empty_snap = SourceSnapshot(source_type, path or Path("not_found"), "", 0, 0.0, "1", 0, 0)
        return SourceLoad(empty_snap, [], warning=f"Source file not found: {path.name if path else source_type}")
    data, base = _read(path)
    jobs: list[ImageJob] = []
    # Treat generated_batch_1, generated_batch_2, etc. the same as generated_batch
    effective_type = "generated_batch" if source_type.startswith("generated_batch") else source_type
    if effective_type in {"post_cards", "generated_batch"}:
        if isinstance(data, list):
            records = data
        elif isinstance(data, dict):
            records_key = "posts" if source_type == "post_cards" else "prompts"
            records = data.get(records_key)
            if records is None:
                records = data.get("prompts") or data.get("posts") or []
        else:
            records = []

        if not isinstance(records, list):
            raise ValueError(f"{path.name}: expected list of prompt records")

        for index, record in enumerate(records):
            record_id = str(record.get("post_id") or record.get("job_id") or record.get("id") or "")
            if not record_id:
                raise ValueError(f"{path.name} record {index} has no post_id or job_id")

            # Extract carousel / sequence grouping if present
            concept_fp = record.get("uniqueness", {}).get("concept_fingerprint", {}) if isinstance(record.get("uniqueness"), dict) else {}
            carousel_id = record.get("carousel_id") or concept_fp.get("carousel_id")
            if not carousel_id and "_slide" in record_id.lower():
                carousel_id = record_id.lower().rsplit("_slide", 1)[0]
            slide_number = record.get("slide_number") or concept_fp.get("slide_number")

            visual_prompt = record.get("full_consolidated_prompt") or record.get("visual_prompt") or record.get("prompt") or ""
            negative_prompt = record.get("master_negative_prompt") or record.get("negative_prompt") or (
                "ugly borders, split frames, letterboxing, pillarboxing, watermarks, signature text, "
                "distorted anatomy, low resolution, blurry faces, bad composition"
            )
            aspect_ratio = str(record.get("target_aspect_ratio") or record.get("aspect_ratio") or config.default_aspect_ratio)

            jobs.append(_job(job_id=record_id.lower(), source_type=source_type, source_file=path, source_index=index,
                             source_record_id=record_id, project_id=carousel_id or record_id,
                             sequence_id=carousel_id, sequence_index=slide_number,
                             visual=visual_prompt,
                             negative=negative_prompt,
                             ratio=aspect_ratio))
        discovered = len(records)
    else:
        sequences = data.get("carousel_sequences")
        if not isinstance(sequences, list):
            raise ValueError(f"{path.name}: expected list 'carousel_sequences'")
        master = (
            "ugly borders, split frames, letterboxing, pillarboxing, watermarks, signature text, "
            "distorted anatomy, low resolution, blurry faces, bad composition"
        )
        style_file = config.project_root / "master_style.json"
        if style_file.exists():
            try:
                master = json.loads(style_file.read_text(encoding="utf-8")).get("master_negative_prompt_long", master)
            except (OSError, json.JSONDecodeError, TypeError, ValueError) as _exc:
                log.debug("Ignored error: %r", _exc)
        index = 0
        for sequence in sequences:
            carousel_id = str(sequence.get("carousel_id") or "")
            slides = sequence.get("slides")
            if not carousel_id or not isinstance(slides, list):
                raise ValueError(f"{path.name}: invalid carousel sequence")
            for slide_index, slide in enumerate(slides, start=1):
                number = int(slide.get("slide_number") or slide_index)
                record_id = f"{carousel_id}_slide_{number:02d}"
                jobs.append(_job(job_id=record_id.lower(), source_type=source_type, source_file=path, source_index=index,
                                 source_record_id=record_id, project_id=carousel_id, sequence_id=carousel_id,
                                 sequence_index=number, visual=slide.get("full_prompt", ""),
                                 negative=slide.get("negative_prompt") or master,
                                 ratio=str(slide.get("target_aspect_ratio") or config.default_aspect_ratio)))
                index += 1
        discovered = index
    snapshot = SourceSnapshot(source_type, base.source_path, base.sha256, base.size_bytes, base.modified_time,
                              base.schema_version, discovered, len(jobs))
    expected = EXPECTED_COUNTS.get(effective_type, EXPECTED_COUNTS.get("generated_batch", (10, 20, 50, 100, 1000)))
    is_valid = discovered in expected if isinstance(expected, tuple) else discovered == expected
    warning = None if is_valid else f"Expected {expected} {source_type} records; found {discovered}."
    return SourceLoad(snapshot, jobs, warning)


def load_sources(config: EngineConfig, selected: list[str]) -> list[SourceLoad]:
    types = list(config.source_paths()) if "all" in selected else selected
    invalid = set(types) - set(config.source_paths())
    if invalid:
        raise ValueError(f"Unknown source(s): {', '.join(sorted(invalid))}")
    return [load_source(config, source_type) for source_type in types]
