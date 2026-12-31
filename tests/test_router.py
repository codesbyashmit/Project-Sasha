from sasha.dive import FakeDiveDriver
from sasha.downloads import Downloads
from sasha.local import LocalState
from sasha.models import State
from sasha.router import Router
from sasha.store import Store
from sasha.work import Work


def test_phrase_corrections_persist_with_project_scope(tmp_path):
    path = tmp_path / "state.sqlite3"
    store = Store(path)
    try:
        local = LocalState(store)
        work = Work(store, tmp_path, FakeDiveDriver(), Downloads(store, tmp_path), None)
        router = Router(work, local)
        assert "Saved phrase" in router.command("teach phrase my notes => summarize notes.md")
        router.project = "Current"
        router.command("teach phrase my notes => summarize revised.md")
    finally:
        store.close()

    store = Store(path)
    try:
        router = Router(Work(store, tmp_path, FakeDiveDriver(), Downloads(store, tmp_path), None), LocalState(store))
        assert router.command("my notes", spoken=True) is None
        router.project = "Current"
        router.command("Sasha, my notes.", spoken=True)
        router.project = "Other"
        router.command("my notes")
        assert {job.payload["path"] for job in store.jobs()} == {"notes.md", "revised.md"}
    finally:
        store.close()


def test_spoken_compound_request_creates_three_durable_records(tmp_path):
    store = Store(tmp_path / "state.sqlite3")
    try:
        work = Work(store, tmp_path, FakeDiveDriver(), Downloads(store, tmp_path), None)
        local = LocalState(store)
        router = Router(work, local, ["http://127.0.0.1/march.pdf"])
        response = router.command(
            "Sasha, collect the PDFs from these tabs, while that's running, summarize my project notes "
            "and remind me at four to review them.", spoken=True,
        )
        assert {job.kind for job in store.jobs()} == {"collect", "notes"}
        assert len(local.reminders()) == 1
        assert "Reminder saved for" in response
    finally:
        store.close()


def test_job_controls_use_only_the_named_job(tmp_path):
    store = Store(tmp_path / "state.sqlite3")
    try:
        work = Work(store, tmp_path, FakeDiveDriver(), Downloads(store, tmp_path), None)
        router = Router(work, LocalState(store), ["http://127.0.0.1/march.pdf"])
        router.command("collect the PDFs and remind me in 2 minutes to review")
        router.command("summarize notes.md")
        router.command("Sasha, pause the PDF job.", spoken=True)
        jobs = {job.kind: job for job in store.jobs()}
        assert jobs["collect"].state == State.PAUSED
        assert jobs["notes"].state == State.QUEUED
        router.command("Sasha, resume the PDF job.", spoken=True)
        assert store.get(jobs["collect"].id).state == State.QUEUED
        router.command("Sasha, cancel the notes job.", spoken=True)
        assert store.get(jobs["notes"].id).state == State.CANCELLED
    finally:
        store.close()
