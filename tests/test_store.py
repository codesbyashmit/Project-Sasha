from datetime import datetime
import logging
from zoneinfo import ZoneInfo

import pytest

from sasha.local import LocalState, reminder_time
from sasha.logs import JsonFormatter
from sasha.models import State
from sasha.policy import scoped_path
from sasha.store import Store


def test_restart_and_lease_expiry(tmp_path):
    ticks = [100.0]
    path = tmp_path / "data.sqlite3"
    store = Store(path, lambda: ticks[0])
    job = store.create("notes", "Test", {"path": "notes.md"})
    with pytest.raises(ValueError):
        store.transition(job.id, State.SUCCEEDED, "Skipped running")
    store.transition(job.id, State.RUNNING, "Reading")
    store.close()

    recovered = Store(path, lambda: ticks[0])
    assert recovered.get(job.id).state == State.RUNNING
    assert recovered.recover_expired() == []
    ticks[0] = 116.0
    assert recovered.recover_expired()[0].id == job.id
    assert recovered.get(job.id).state == State.RECOVERING
    assert [row["event"] for row in reversed(recovered.timeline())] == ["created", "running", "recovering"]
    recovered.close()


def test_approval_is_bound_to_revision_and_payload(tmp_path):
    store = Store(tmp_path / "data.sqlite3")
    job = store.create("simulated_message", "Test", {"recipient": "local", "message": "One"})
    store.transition(job.id, State.RUNNING, "Starting")
    waiting = store.transition(job.id, State.APPROVAL, "Review")
    fingerprint = store.fingerprint(waiting)
    store.steer(job.id, {"recipient": "local", "message": "Two"})
    with pytest.raises(ValueError, match="changed"):
        store.approve(job.id, fingerprint)
    assert not store.approved(store.get(job.id))
    store.approve(job.id, store.fingerprint(store.get(job.id)))
    assert store.approved(store.get(job.id))
    assert store.get(job.id).state == State.QUEUED
    store.close()


def test_reminder_outlives_model_and_restart(tmp_path):
    path = tmp_path / "data.sqlite3"
    zone = ZoneInfo("America/New_York")
    now = datetime(2026, 1, 2, 16, 5, tzinfo=zone).timestamp()
    store = Store(path, lambda: now)
    local = LocalState(store)
    due = reminder_time("at 4 pm", now, zone)
    assert due.day == 3
    reminder = local.add_reminder("Review", due)
    assert local.claim_due() == []
    store.close()

    store = Store(path, lambda: due.timestamp() + 100)
    assert LocalState(store).claim_due()[0]["id"] == reminder
    store.close()
    store = Store(path, lambda: due.timestamp() + 200)
    assert LocalState(store).claim_due() == []
    assert LocalState(store).reminders()[0]["timezone"] == "America/New_York"
    store.close()


def test_dst_and_ambiguous_time():
    zone = ZoneInfo("America/New_York")
    now = datetime(2026, 11, 1, 0, 30, tzinfo=zone).timestamp()
    with pytest.raises(ValueError, match="clock change"):
        reminder_time("at 1:30 am", now, zone)
    with pytest.raises(ValueError):
        reminder_time("at four", now, zone)
    assert reminder_time("in 2 hours", now, zone).timestamp() - now == 7200


def test_memory_update_delete_and_scope(tmp_path):
    store = Store(tmp_path / "data.sqlite3")
    service = LocalState(store)
    service.remember("Alpha", "usual report", "First")
    service.remember("Alpha", "usual report", "Second")
    service.remember("Beta", "usual report", "Different")
    assert [r["value"] for r in service.memories("ALPHA")] == ["Second"]
    with pytest.raises(ValueError, match="credentials"):
        service.remember("Alpha", "API key", "fake")
    service.forget("alpha", "usual report")
    assert service.memories("alpha") == []
    assert service.memories("beta")[0]["value"] == "Different"
    service.clear_project("beta")
    assert service.memories("beta") == []
    store.close()


@pytest.mark.parametrize("relative", ["../outside.txt", "some/../../outside", ".env", ".git/config", "NUL"])
def test_workspace_path_policy_rejects_escape(tmp_path, relative):
    with pytest.raises(ValueError):
        scoped_path(tmp_path, relative)


def test_redaction_keeps_correlation_id():
    record = logging.LogRecord("sasha", 30, "test", 1, "Denied Bearer fake.secret", (), None)
    record.job_id = "job-123"
    result = JsonFormatter().format(record)
    assert "fake.secret" not in result
    assert "[redacted]" in result and "job-123" in result

