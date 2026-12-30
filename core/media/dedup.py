"""Pure-Python SHA-256 + 64-bit average perceptual hash (aHash) deduplication."""
from __future__ import annotations

import logging
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError

from core.media.validator import sha256_file

log = logging.getLogger("core.media.dedup")


def compute_ahash(path: Path, hash_size: int = 8) -> int:
    """Compute a 64-bit average perceptual hash (returns 0 on failure)."""
    try:
        with Image.open(path) as img:
            small = img.convert("L").resize((hash_size, hash_size), Image.Resampling.LANCZOS)
            pixels = list(small.tobytes())
            mean = sum(pixels) / len(pixels)
            value = 0
            for px in pixels:
                value = (value << 1) | (1 if px >= mean else 0)
            return value
    except (UnidentifiedImageError, OSError, ValueError, ZeroDivisionError) as exc:
        log.warning("AHASH_FAILED path=%s error=%r", path, exc)
        return 0


def hamming_distance(hash_a: int, hash_b: int) -> int:
    """Number of differing bits between two 64-bit hashes."""
    return (hash_a ^ hash_b).bit_count()


class ArtifactDeduplicator:
    """Tracks exact SHA-256 and perceptual aHash fingerprints for any batch or campaign."""

    def __init__(self, db_conn: sqlite3.Connection | None = None, *, max_distance: int = 10):
        self.conn = db_conn
        self.max_distance = int(max_distance)
        self._mem_sha: dict[str, str] = {}
        self._mem_ahash: dict[str, int] = {}
        if self.conn is not None:
            self._ensure_table()

    def staged_copy(self) -> ArtifactDeduplicator:
        """Stage one job against the last committed in-memory campaign index."""
        if self.conn is not None:
            raise ValueError("Staging requires an in-memory index")
        copy = ArtifactDeduplicator(max_distance=self.max_distance)
        copy._mem_sha = self._mem_sha.copy()
        copy._mem_ahash = self._mem_ahash.copy()
        return copy

    def _ensure_table(self) -> None:
        if self.conn is None:
            return
        try:
            self.conn.execute(
                """CREATE TABLE IF NOT EXISTS artifact_fingerprints (
                    item_id TEXT PRIMARY KEY,
                    sha256 TEXT,
                    ahash TEXT,
                    created_at TEXT
                )"""
            )
            self.conn.commit()
        except sqlite3.Error as exc:
            log.debug("DEDUP_SCHEMA_ERR error=%r", exc)

    def check_and_record(self, path: Path, item_id: str) -> list[dict[str, Any]]:
        """Check exact SHA-256 and near-duplicate aHash; record current item; return matches."""
        matches: list[dict[str, Any]] = []
        try:
            sha = sha256_file(path)
        except OSError as exc:
            log.debug("DEDUP_SHA_ERR path=%s error=%r", path, exc)
            sha = ""
        phash = compute_ahash(path)

        existing_sha, existing_ahash = self._load_existing(item_id)
        for other_id, other_sha in existing_sha.items():
            if sha and other_sha == sha:
                matches.append({"item_id": other_id, "kind": "exact_sha256", "hamming_distance": 0})
        if phash != 0:
            already = {m["item_id"] for m in matches}
            for other_id, other_hash in existing_ahash.items():
                if other_id in already or other_hash == 0:
                    continue
                dist = hamming_distance(phash, other_hash)
                if dist <= self.max_distance:
                    matches.append({"item_id": other_id, "kind": "perceptual_ahash", "hamming_distance": dist})

        self._store(item_id, sha, phash)
        return matches

    def _load_existing(self, exclude_id: str) -> tuple[dict[str, str], dict[str, int]]:
        if self.conn is None:
            return (
                {k: v for k, v in self._mem_sha.items() if k != exclude_id},
                {k: v for k, v in self._mem_ahash.items() if k != exclude_id},
            )
        shas: dict[str, str] = {}
        hashes: dict[str, int] = {}
        try:
            rows = self.conn.execute(
                "SELECT item_id, sha256, ahash FROM artifact_fingerprints WHERE item_id != ?",
                (exclude_id,),
            ).fetchall()
            for r_id, r_sha, r_ah in rows:
                if r_sha:
                    shas[str(r_id)] = str(r_sha)
                if r_ah:
                    try:
                        hashes[str(r_id)] = int(r_ah, 16)
                    except (ValueError, TypeError):
                        continue
        except sqlite3.Error as exc:
            log.debug("DEDUP_LOAD_ERR error=%r", exc)
        return shas, hashes

    def _store(self, item_id: str, sha: str, phash: int) -> None:
        if self.conn is None:
            if sha:
                self._mem_sha[item_id] = sha
            if phash:
                self._mem_ahash[item_id] = phash
            return
        try:
            self.conn.execute(
                "INSERT OR REPLACE INTO artifact_fingerprints (item_id, sha256, ahash, created_at) VALUES (?, ?, ?, ?)",
                (item_id, sha, hex(phash) if phash else "", datetime.now(UTC).isoformat()),
            )
            self.conn.commit()
        except sqlite3.Error as exc:
            log.debug("DEDUP_STORE_ERR item=%s error=%r", item_id, exc)
