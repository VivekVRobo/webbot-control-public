CREATE TABLE IF NOT EXISTS schema_metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS source_snapshots (
    id INTEGER PRIMARY KEY,
    source_type TEXT NOT NULL,
    source_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    modified_time REAL NOT NULL,
    schema_version TEXT NOT NULL,
    discovered_count INTEGER NOT NULL,
    normalized_count INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(source_path, sha256)
);

CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    source_snapshot_id INTEGER NOT NULL REFERENCES source_snapshots(id),
    source_type TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_index INTEGER NOT NULL,
    source_record_id TEXT NOT NULL,
    project_id TEXT,
    sequence_id TEXT,
    sequence_index INTEGER,
    visual_prompt TEXT NOT NULL,
    negative_prompt TEXT NOT NULL,
    requested_format TEXT NOT NULL,
    requested_aspect_ratio TEXT NOT NULL,
    final_prompt TEXT NOT NULL,
    prompt_hash TEXT NOT NULL,
    status TEXT NOT NULL,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    claimed_by TEXT,
    claim_started_at TEXT,
    lease_expires_at TEXT,
    output_path TEXT,
    output_hash TEXT,
    output_size INTEGER,
    output_width INTEGER,
    output_height INTEGER,
    acquisition_method TEXT,
    last_error_code TEXT,
    last_error TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_prompt_hash ON jobs(prompt_hash);

CREATE TABLE IF NOT EXISTS job_attempts (
    id INTEGER PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES jobs(job_id),
    attempt_number INTEGER NOT NULL,
    run_id TEXT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    outcome TEXT,
    error_code TEXT,
    error_message TEXT,
    UNIQUE(job_id, attempt_number)
);

CREATE TABLE IF NOT EXISTS artifacts (
    id INTEGER PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES jobs(job_id),
    path TEXT NOT NULL,
    extension TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    byte_size INTEGER NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    aspect_ratio REAL NOT NULL,
    sha256 TEXT NOT NULL,
    acquisition_method TEXT NOT NULL,
    validation_timestamp TEXT NOT NULL,
    quarantined_reason TEXT
);

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    mode TEXT NOT NULL,
    engine_version TEXT NOT NULL,
    status TEXT NOT NULL,
    report_path TEXT
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    run_id TEXT,
    job_id TEXT,
    event_type TEXT NOT NULL,
    old_status TEXT,
    new_status TEXT,
    payload_json TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_job ON events(job_id, id);

CREATE TABLE IF NOT EXISTS operator_decisions (
    id INTEGER PRIMARY KEY,
    subject_type TEXT NOT NULL,
    subject_key TEXT NOT NULL,
    decision TEXT NOT NULL,
    detail TEXT,
    run_id TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(subject_type, subject_key)
);
