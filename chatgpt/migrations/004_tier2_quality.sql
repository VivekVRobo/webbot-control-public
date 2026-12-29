-- Tier 2 Migration: Generation Intelligence & Quality
-- Adds three new tables for prompt analysis, visual quality scoring, and perceptual dedup.

CREATE TABLE IF NOT EXISTS prompt_quality_reports (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id          TEXT NOT NULL REFERENCES jobs(job_id),
    run_id          TEXT,
    status          TEXT NOT NULL,   -- PROMPT_VALID / PROMPT_WARN / PROMPT_INVALID
    word_count      INTEGER NOT NULL DEFAULT 0,
    issues_json     TEXT NOT NULL DEFAULT '[]',
    has_deity       INTEGER NOT NULL DEFAULT 0,
    has_negative    INTEGER NOT NULL DEFAULT 0,
    has_format      INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pqr_job ON prompt_quality_reports(job_id);
CREATE INDEX IF NOT EXISTS idx_pqr_status ON prompt_quality_reports(status);

CREATE TABLE IF NOT EXISTS quality_reports (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id             TEXT NOT NULL REFERENCES jobs(job_id),
    artifact_path      TEXT NOT NULL,
    technical_score    REAL NOT NULL DEFAULT 0.0,
    resolution_score   REAL NOT NULL DEFAULT 0.0,
    sharpness_score    REAL NOT NULL DEFAULT 0.0,
    brightness_score   REAL NOT NULL DEFAULT 0.0,
    contrast_score     REAL NOT NULL DEFAULT 0.0,
    format_score       REAL NOT NULL DEFAULT 0.0,
    overall_score      REAL NOT NULL DEFAULT 0.0,
    flags_json         TEXT NOT NULL DEFAULT '[]',
    evaluated_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_qr_job ON quality_reports(job_id);
CREATE INDEX IF NOT EXISTS idx_qr_score ON quality_reports(overall_score);

CREATE TABLE IF NOT EXISTS perceptual_hashes (
    job_id      TEXT PRIMARY KEY REFERENCES jobs(job_id),
    phash       TEXT NOT NULL,
    computed_at TEXT NOT NULL
);
