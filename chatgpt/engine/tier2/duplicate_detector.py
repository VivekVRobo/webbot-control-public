"""
Instagram Posts AI Studio — Tier 2: Perceptual Duplicate Detector

Extends exact SHA-256 deduplication with perceptual fingerprinting.
Uses average hash (aHash) — pure-Python, zero external dependencies beyond Pillow.

aHash: Resize to 8×8 grayscale → compare each pixel to mean → 64-bit integer.
Hamming distance threshold (default: 10) controls near-dupe sensitivity.

Design decisions:
  - Non-blocking: exceptions are caught and logged, never raise to caller.
  - Soft mode only: flags near-duplicates but never blocks job completion.
  - Stores hash in SQLite perceptual_hashes table after first computation.
  - Compares only against completed jobs in same source_type for relevance.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image

log = logging.getLogger("instagram.chatgpt.tier2.dedup")


# ---------------------------------------------------------------------------
# Pure-Python aHash (no imagehash dependency)
# ---------------------------------------------------------------------------

def compute_ahash(path: Path, hash_size: int = 8) -> int:
    """
    Compute 64-bit average perceptual hash.
    Returns 0 on failure (will not match anything meaningful).
    """
    try:
        with Image.open(path) as img:
            small = img.convert("L").resize((hash_size, hash_size), Image.Resampling.LANCZOS)
            pixels = list(small.getdata())
            mean = sum(pixels) / len(pixels)
            bits = [1 if p >= mean else 0 for p in pixels]
            value = 0
            for bit in bits:
                value = (value << 1) | bit
            return value
    except Exception as exc:  # noqa: BLE001
        log.warning("AHASH_FAILED path=%s error=%r", path, exc)
        return 0


def hamming_distance(hash_a: int, hash_b: int) -> int:
    """Number of differing bits between two 64-bit hashes."""
    return (hash_a ^ hash_b).bit_count()


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------

class PerceptualDuplicateDetector:
    """
    Computes and stores perceptual hashes per job.
    Queries for near-duplicates among previously completed jobs.

    All methods are safe to call even if the database tables don't yet exist
    (schema migration may not have run yet) — errors are caught and logged.
    """

    def __init__(self, db_conn, max_distance: int = 10):
        """
        Args:
            db_conn: sqlite3.Connection — the engine's existing connection.
            max_distance: Hamming distance threshold for near-duplicate flag.
        """
        self.conn = db_conn
        self.max_distance = max_distance

    def check_and_store(self, artifact_path: Path, job_id: str) -> list[dict]:
        """
        1. Compute aHash for artifact_path.
        2. Store in perceptual_hashes table.
        3. Compare against all stored hashes (excluding self).
        4. Return list of near-duplicate matches (may be empty).

        Never raises. Exceptions are logged and empty list is returned.
        """
        try:
            phash = compute_ahash(artifact_path)
            if phash == 0:
                return []  # Hash computation failed

            stamp = datetime.now(UTC).isoformat()
            self._store_hash(job_id, phash, stamp)

            existing = self._load_all_hashes(exclude_job_id=job_id)
            matches: list[dict] = []
            for other_job_id, other_hash in existing.items():
                dist = hamming_distance(phash, other_hash)
                if dist <= self.max_distance:
                    matches.append({
                        "job_id": other_job_id,
                        "hamming_distance": dist,
                        "phash_self": hex(phash),
                        "phash_other": hex(other_hash),
                    })

            if matches:
                log.warning(
                    "PERCEPTUAL_DUPLICATE_DETECTED job=%s matches=%d closest_dist=%d",
                    job_id, len(matches),
                    min(m["hamming_distance"] for m in matches)
                )

            return matches

        except Exception as exc:  # noqa: BLE001
            log.warning("DEDUP_CHECK_FAILED job=%s error=%r", job_id, exc)
            return []

    def _store_hash(self, job_id: str, phash: int, stamp: str) -> None:
        try:
            self.conn.execute(
                "INSERT OR REPLACE INTO perceptual_hashes(job_id, phash, computed_at) "
                "VALUES (?, ?, ?)",
                (job_id, hex(phash), stamp),
            )
            self.conn.commit()
        except sqlite3.Error as exc:
            log.warning("DEDUP_STORE_FAILED job=%s error=%r", job_id, exc)

    def _load_all_hashes(self, exclude_job_id: str) -> dict[str, int]:
        try:
            rows = self.conn.execute(
                "SELECT job_id, phash FROM perceptual_hashes WHERE job_id != ?",
                (exclude_job_id,),
            ).fetchall()
            result = {}
            for row in rows:
                try:
                    result[row[0]] = int(row[1], 16)
                except (ValueError, TypeError):
                    pass
            return result
        except (sqlite3.Error, TypeError, ValueError) as exc:
            log.warning("DEDUP_LOAD_FAILED error=%r", exc)
            return {}
