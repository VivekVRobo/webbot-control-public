-- Tier 3 Migration: Production Automation & Orchestration
-- Adds campaign management, scheduling, resource monitoring,
-- publishing pipeline, storage catalog tables.

-- ── Campaigns ──────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS campaigns (
    campaign_id        TEXT PRIMARY KEY,
    name               TEXT NOT NULL,
    deity              TEXT NOT NULL,
    theme              TEXT NOT NULL DEFAULT '',
    formats_json       TEXT NOT NULL DEFAULT '["4:5"]',
    quality_min_score  REAL NOT NULL DEFAULT 0.0,
    destinations_json  TEXT NOT NULL DEFAULT '["local"]',
    status             TEXT NOT NULL DEFAULT 'PLANNED',
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_campaigns_status ON campaigns(status);
CREATE INDEX IF NOT EXISTS idx_campaigns_deity  ON campaigns(deity);

-- ── Campaign ↔ Job links (with priority and dependencies) ──────────────────

CREATE TABLE IF NOT EXISTS campaign_jobs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id         TEXT NOT NULL REFERENCES campaigns(campaign_id),
    job_id              TEXT NOT NULL REFERENCES jobs(job_id),
    priority            TEXT NOT NULL DEFAULT 'NORMAL',
    depends_on_job_id   TEXT REFERENCES jobs(job_id),
    starvation_counter  INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL,
    UNIQUE(campaign_id, job_id)
);
CREATE INDEX IF NOT EXISTS idx_cj_campaign  ON campaign_jobs(campaign_id);
CREATE INDEX IF NOT EXISTS idx_cj_priority  ON campaign_jobs(priority);
CREATE INDEX IF NOT EXISTS idx_cj_depends   ON campaign_jobs(depends_on_job_id);

-- ── Durable Schedules ──────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS schedules (
    schedule_id     TEXT PRIMARY KEY,
    campaign_id     TEXT NOT NULL REFERENCES campaigns(campaign_id),
    schedule_type   TEXT NOT NULL,   -- 'ONCE' | 'RECURRING'
    run_at_utc      TEXT,            -- ISO-8601 for ONCE schedules
    cron_expr       TEXT,            -- cron expression for RECURRING
    window_hours    INTEGER,         -- campaign window hours for RECURRING
    last_triggered  TEXT,            -- ISO-8601 of last trigger
    trigger_count   INTEGER NOT NULL DEFAULT 0,
    active          INTEGER NOT NULL DEFAULT 1,
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_schedules_campaign ON schedules(campaign_id);
CREATE INDEX IF NOT EXISTS idx_schedules_active   ON schedules(active, run_at_utc);

-- ── Batch Control Flags ────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS batch_controls (
    campaign_id     TEXT PRIMARY KEY REFERENCES campaigns(campaign_id),
    is_paused       INTEGER NOT NULL DEFAULT 0,
    paused_at       TEXT,
    resumed_at      TEXT,
    pause_reason    TEXT,
    updated_at      TEXT NOT NULL
);

-- ── Publishing Records ─────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS publish_records (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id          TEXT NOT NULL REFERENCES jobs(job_id),
    campaign_id     TEXT REFERENCES campaigns(campaign_id),
    artifact_path   TEXT NOT NULL,
    destination     TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'PENDING',
    output_path     TEXT,
    error_message   TEXT,
    attempt         INTEGER NOT NULL DEFAULT 1,
    published_at    TEXT,
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pub_job      ON publish_records(job_id);
CREATE INDEX IF NOT EXISTS idx_pub_campaign ON publish_records(campaign_id);
CREATE INDEX IF NOT EXISTS idx_pub_status   ON publish_records(status);

-- ── Storage Catalog ────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS storage_catalog (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id          TEXT REFERENCES jobs(job_id),
    path            TEXT NOT NULL UNIQUE,
    storage_class   TEXT NOT NULL,   -- FINAL/SOURCE/DIAGNOSTIC/FAILED/AUDIT/TEMPORARY
    retain_until    TEXT,            -- ISO-8601 expiry; NULL = forever
    classified_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sc_class       ON storage_catalog(storage_class);
CREATE INDEX IF NOT EXISTS idx_sc_retain      ON storage_catalog(retain_until);

-- ── Resource Snapshots ─────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS resource_snapshots (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id              TEXT,
    active_workers      INTEGER NOT NULL DEFAULT 0,
    queue_depth         INTEGER NOT NULL DEFAULT 0,
    retry_load          INTEGER NOT NULL DEFAULT 0,
    completed_last_min  INTEGER NOT NULL DEFAULT 0,
    memory_mb           REAL,
    snapshot_at         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rs_time ON resource_snapshots(snapshot_at);
