CREATE TABLE jobs (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, payload TEXT NOT NULL,
    state TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0, updated REAL NOT NULL,
    lease_until REAL, next_step TEXT NOT NULL, result TEXT
);
CREATE INDEX job_queue ON jobs(state, updated);

CREATE TABLE job_events (
    seq INTEGER PRIMARY KEY, job_id TEXT NOT NULL REFERENCES jobs(id),
    time REAL NOT NULL, event TEXT NOT NULL, detail TEXT NOT NULL
);
CREATE INDEX events_by_job ON job_events(job_id, seq);

CREATE TABLE side_effects (
    job_id TEXT NOT NULL REFERENCES jobs(id), key TEXT NOT NULL, target TEXT NOT NULL,
    fingerprint TEXT NOT NULL, status TEXT NOT NULL, PRIMARY KEY(job_id, key)
);
CREATE TABLE artifacts (
    job_id TEXT NOT NULL REFERENCES jobs(id), path TEXT NOT NULL, fingerprint TEXT NOT NULL,
    verified REAL NOT NULL, PRIMARY KEY(job_id, path)
);
CREATE TABLE approvals (
    job_id TEXT PRIMARY KEY REFERENCES jobs(id), fingerprint TEXT NOT NULL,
    approved REAL NOT NULL
);
CREATE TABLE memories (
    project TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
    updated REAL NOT NULL, provenance TEXT NOT NULL, PRIMARY KEY(project, key)
);
CREATE TABLE reminders (
    id TEXT PRIMARY KEY, text TEXT NOT NULL, due REAL NOT NULL, timezone TEXT NOT NULL,
    created REAL NOT NULL, fired REAL
);
CREATE INDEX reminder_due ON reminders(fired, due);
CREATE TABLE conversation_messages (
    seq INTEGER PRIMARY KEY, role TEXT NOT NULL, text TEXT NOT NULL, time REAL NOT NULL
);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);

