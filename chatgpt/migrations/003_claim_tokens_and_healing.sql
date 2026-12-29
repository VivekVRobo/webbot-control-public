ALTER TABLE jobs ADD COLUMN claim_token TEXT;
ALTER TABLE jobs ADD COLUMN healing_attempt_count INTEGER DEFAULT 0;

CREATE TABLE IF NOT EXISTS healing_events (
    event_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES jobs(job_id),
    run_id TEXT NOT NULL,
    original_prompt TEXT NOT NULL,
    healed_prompt TEXT NOT NULL,
    healing_reason TEXT NOT NULL,
    healing_rules TEXT,
    attempt_number INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_lease_claim ON jobs(status, lease_expires_at);
CREATE INDEX IF NOT EXISTS idx_healing_events_job ON healing_events(job_id);
