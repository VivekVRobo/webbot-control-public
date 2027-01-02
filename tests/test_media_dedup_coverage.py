"""Focused coverage tests for core.media.dedup (in-memory, SQLite, staging, and error paths)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from PIL import Image

from core.media.dedup import ArtifactDeduplicator, compute_ahash, hamming_distance


def _make_split_image(path: Path, left: int, right: int, size: tuple[int, int] = (32, 32)) -> Path:
    img = Image.new("L", size, color=left)
    for x in range(size[0] // 2, size[0]):
        for y in range(size[1]):
            img.putpixel((x, y), right)
    img.save(path)
    return path


def test_ahash_valid_and_invalid_and_hamming(tmp_path: Path):
    img_a = _make_split_image(tmp_path / "a.png", 10, 240)
    img_b = _make_split_image(tmp_path / "b.png", 12, 238)
    ha = compute_ahash(img_a)
    hb = compute_ahash(img_b)
    assert ha != 0
    assert hamming_distance(ha, hb) == 0

    bad = tmp_path / "corrupt.png"
    bad.write_bytes(b"not an image")
    assert compute_ahash(bad) == 0
    assert compute_ahash(tmp_path / "missing.png") == 0


def test_in_memory_dedup_exact_perceptual_and_staged_isolation(tmp_path: Path):
    img1 = _make_split_image(tmp_path / "1.png", 0, 255)
    img1_copy = tmp_path / "1_copy.png"
    img1_copy.write_bytes(img1.read_bytes())
    # Slightly different pixel brightness (different SHA-256, identical aHash)
    img1_near = _make_split_image(tmp_path / "1_near.png", 5, 250)

    dedup = ArtifactDeduplicator(max_distance=4)
    assert dedup.check_and_record(img1, "item1") == []

    # Staged copy sees committed items without mutating parent
    staged = dedup.staged_copy()
    exact_hits = staged.check_and_record(img1_copy, "item2")
    assert exact_hits == [{"item_id": "item1", "kind": "exact_sha256", "hamming_distance": 0}]
    assert "item2" not in dedup._mem_sha

    # Near duplicate detected by perceptual aHash only
    near_hits = dedup.check_and_record(img1_near, "item3")
    assert len(near_hits) == 1
    assert near_hits[0]["kind"] == "perceptual_ahash"
    assert near_hits[0]["hamming_distance"] <= 4

    # Missing file degrades gracefully without crashing
    assert dedup.check_and_record(tmp_path / "gone.png", "item4") == []


def test_sqlite_dedup_roundtrip_corrupt_hex_and_staging_guard(tmp_path: Path):
    img1 = _make_split_image(tmp_path / "s1.png", 20, 220)
    img2 = tmp_path / "s2.png"
    img2.write_bytes(img1.read_bytes())

    conn = sqlite3.connect(":memory:")
    try:
        dedup = ArtifactDeduplicator(db_conn=conn, max_distance=5)
        with pytest.raises(ValueError, match="in-memory"):
            dedup.staged_copy()

        assert dedup.check_and_record(img1, "a") == []
        # Inject malformed hex row + zero-hash row to exercise defensive load branches
        conn.execute(
            "INSERT INTO artifact_fingerprints (item_id, sha256, ahash, created_at) VALUES (?, ?, ?, ?)",
            ("bad_hex", "deadbeef", "not-hex", "2027-01-02T00:00:00Z"),
        )
        conn.execute(
            "INSERT INTO artifact_fingerprints (item_id, sha256, ahash, created_at) VALUES (?, ?, ?, ?)",
            ("zero_hash", "", "", "2027-01-02T00:00:00Z"),
        )
        conn.commit()

        matches = dedup.check_and_record(img2, "b")
        assert matches == [{"item_id": "a", "kind": "exact_sha256", "hamming_distance": 0}]
        # Re-checking same item excludes itself
        assert dedup.check_and_record(img1, "a") == [{"item_id": "b", "kind": "exact_sha256", "hamming_distance": 0}]
    finally:
        conn.close()


def test_sqlite_dedup_handles_closed_connection_errors(tmp_path: Path):
    img = _make_split_image(tmp_path / "c.png", 0, 255)
    conn = sqlite3.connect(":memory:")
    dedup = ArtifactDeduplicator(db_conn=conn)
    conn.close()

    # Schema, load, and store errors on closed connection must degrade safely
    dedup._ensure_table()
    assert dedup.check_and_record(img, "x") == []
