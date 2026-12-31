import hashlib
import json
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path
from uuid import uuid4

from .models import Job, State, TRANSITIONS


def encode(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class Store:
    def __init__(self, path: Path, clock: Callable[[], float] = time.time):
        self.clock = clock
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA busy_timeout=5000")
        with self.write():
            self.db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY)")
            if self.db.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0] is None:
                for statement in files("sasha").joinpath("schema.sql").read_text(encoding="utf-8").split(";"):
                    if statement.strip():
                        self.db.execute(statement)
                self.db.execute("INSERT INTO schema_migrations VALUES (1)")

    @contextmanager
    def write(self) -> Iterator[None]:
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.rollback()
            raise
        else:
            self.db.commit()

    def close(self) -> None:
        self.db.close()

    def event(self, job_id: str, event: str, detail: str) -> None:
        self.db.execute(
            "INSERT INTO job_events(job_id, time, event, detail) VALUES (?, ?, ?, ?)",
            (job_id, self.clock(), event, detail[:4000]),
        )

    def create(self, kind: str, title: str, payload: dict) -> Job:
        job_id = str(uuid4())
        with self.write():
            count = self.db.execute(
                "SELECT COUNT(*) FROM jobs WHERE state NOT IN ('succeeded','failed','cancelled')"
            ).fetchone()[0]
            if count >= 100:
                raise ValueError("The job queue is full.")
            self.db.execute(
                "INSERT INTO jobs(id,kind,title,payload,state,updated,next_step) VALUES (?,?,?,?,?,?,?)",
                (job_id, kind, title, encode(payload), State.QUEUED, self.clock(), "Wait for worker"),
            )
            self.event(job_id, "created", title)
        return self.get(job_id)

    def get(self, job_id: str) -> Job:
        row = self.db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise ValueError("Unknown job.")
        return self._job(row)

    @staticmethod
    def _job(row: sqlite3.Row) -> Job:
        data = dict(row)
        data["payload"] = json.loads(data["payload"])
        return Job.model_validate(data)

    def jobs(self, state: State | None = None) -> list[Job]:
        if state is None:
            rows = self.db.execute("SELECT * FROM jobs ORDER BY updated DESC LIMIT 100")
        else:
            rows = self.db.execute("SELECT * FROM jobs WHERE state=? ORDER BY updated LIMIT 100", (state,))
        return [self._job(row) for row in rows]

    def transition(self, job_id: str, state: State, detail: str, *, result: str | None = None) -> Job:
        with self.write():
            job = self.get(job_id)
            if state not in TRANSITIONS[job.state]:
                raise ValueError(f"Cannot change {job.state} to {state}.")
            lease = self.clock() + 15 if state == State.RUNNING else None
            self.db.execute(
                "UPDATE jobs SET state=?,updated=?,lease_until=?,next_step=?,result=? WHERE id=?",
                (state, self.clock(), lease, detail, result, job_id),
            )
            self.event(job_id, state, detail)
        return self.get(job_id)

    def progress(self, job_id: str, detail: str) -> None:
        with self.write():
            self.db.execute("UPDATE jobs SET next_step=?,updated=? WHERE id=?", (detail, self.clock(), job_id))
            self.event(job_id, "progress", detail)

    def heartbeat(self, job_id: str) -> None:
        self.db.execute("UPDATE jobs SET lease_until=? WHERE id=? AND state=?",
                        (self.clock() + 15, job_id, State.RUNNING))

    def recover_expired(self, active_workers: frozenset[str] = frozenset()) -> list[Job]:
        for job in self.jobs(State.RUNNING):
            if job.id not in active_workers and job.lease_until is not None and job.lease_until <= self.clock():
                self.transition(job.id, State.RECOVERING, "Previous worker lease expired")
        return self.jobs(State.RECOVERING)

    def steer(self, job_id: str, payload: dict) -> Job:
        with self.write():
            job = self.get(job_id)
            if job.state not in {State.QUEUED, State.RUNNING, State.PAUSED, State.APPROVAL}:
                raise ValueError("This job cannot be steered in its current state.")
            self.db.execute(
                "UPDATE jobs SET payload=?,revision=revision+1,updated=? WHERE id=?",
                (encode(payload), self.clock(), job_id),
            )
            self.db.execute("DELETE FROM approvals WHERE job_id=?", (job_id,))
            self.event(job_id, "steered", "Updated instruction")
        return self.get(job_id)

    @staticmethod
    def fingerprint(job: Job) -> str:
        return hashlib.sha256(encode([job.kind, job.revision, job.payload]).encode()).hexdigest()

    def approve(self, job_id: str, fingerprint: str) -> None:
        with self.write():
            job = self.get(job_id)
            if job.state != State.APPROVAL or self.fingerprint(job) != fingerprint:
                raise ValueError("The action changed. Review the latest request.")
            self.db.execute(
                "INSERT OR REPLACE INTO approvals VALUES (?,?,?)", (job_id, fingerprint, self.clock()),
            )
            self.event(job_id, "approved", "Exact action approved in native UI")
        self.transition(job_id, State.QUEUED, "Approved action queued")

    def approved(self, job: Job) -> bool:
        return self.db.execute("SELECT 1 FROM approvals WHERE job_id=? AND fingerprint=?",
                               (job.id, self.fingerprint(job))).fetchone() is not None

    def effects(self, job_id: str) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM side_effects WHERE job_id=? ORDER BY key", (job_id,)).fetchall()

    def prepare_effect(self, job_id: str, key: str, target: str, fingerprint: str) -> None:
        with self.write():
            self.db.execute("INSERT INTO side_effects VALUES (?,?,?,?,?)",
                            (job_id, key, target, fingerprint, "pending"))
            self.event(job_id, "effect_pending", key)

    def verify_effect(self, job_id: str, key: str, *, artifact: bool = False) -> None:
        with self.write():
            effect = self.db.execute("SELECT * FROM side_effects WHERE job_id=? AND key=?",
                                     (job_id, key)).fetchone()
            if effect is None:
                raise ValueError("Missing prepared effect.")
            self.db.execute("UPDATE side_effects SET status='verified' WHERE job_id=? AND key=?", (job_id, key))
            if artifact:
                self.db.execute("INSERT OR REPLACE INTO artifacts VALUES (?,?,?,?)",
                                (job_id, effect["target"], effect["fingerprint"], self.clock()))
            self.event(job_id, "verified", effect["target"])

    def artifacts(self, job_id: str) -> list[str]:
        return [row[0] for row in self.db.execute(
            "SELECT path FROM artifacts WHERE job_id=? ORDER BY path", (job_id,)
        )]

    def timeline(self) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM job_events ORDER BY seq DESC LIMIT 200").fetchall()

