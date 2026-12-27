import asyncio
from datetime import datetime
from urllib.request import urlopen

import pytest

from sasha.demo import demo_server
from sasha.dive import FakeDiveDriver
from sasha.downloads import Downloads
from sasha.local import LocalState
from sasha.models import State
from sasha.router import Router
from sasha.store import Store
from sasha.work import Work


async def verified(_app):
    return True


async def pump(work, predicate):
    async with asyncio.timeout(5):
        while not predicate():
            await work.tick()
            await asyncio.sleep(0.02)


@pytest.fixture
def state(tmp_path):
    store = Store(tmp_path / "state.sqlite3")
    yield store
    store.close()


async def test_global_input_serialized_but_notes_progress(tmp_path, state):
    class HeldDriver(FakeDiveDriver):
        async def open_app(self, app):
            self.opened.append(app)
            await release.wait()

    release = asyncio.Event()
    driver = HeldDriver()
    download = Downloads(state, tmp_path)
    work = Work(state, tmp_path, driver, download, verified)
    (tmp_path / "notes.md").write_text("# Test notes", encoding="utf-8")
    one = work.submit("open_app", "First UI job", {"app": "Calculator"})
    two = work.submit("open_app", "Second UI job", {"app": "Notepad"})
    notes = work.submit("notes", "Background notes", {"path": "notes.md"})
    try:
        await pump(work, lambda: state.get(notes.id).state == State.SUCCEEDED)
        assert driver.opened == ["Calculator"]
        assert state.get(one.id).state == State.RUNNING
        assert state.get(two.id).state == State.RUNNING
        release.set()
        await pump(work, lambda: state.get(two.id).state == State.SUCCEEDED)
        assert driver.opened == ["Calculator", "Notepad"]
    finally:
        await work.close()


async def test_emergency_stop_blocks_followup_tool(tmp_path, state):
    class HeldDriver(FakeDiveDriver):
        async def open_app(self, app):
            self.opened.append(app)
            await asyncio.Event().wait()

    driver = HeldDriver()
    work = Work(state, tmp_path, driver, Downloads(state, tmp_path), verified)
    first = work.submit("open_app", "First", {"app": "Calculator"})
    second = work.submit("open_app", "Second", {"app": "Notepad"})
    try:
        await pump(work, lambda: bool(driver.opened))
        work.stop()
        await asyncio.sleep(0.04)
        assert state.get(first.id).state == State.CANCELLED
        assert state.get(second.id).state == State.CANCELLED
        assert driver.opened == ["Calculator"]
    finally:
        await work.close()


async def test_ambiguous_desktop_action_blocks_after_recovery(tmp_path, state):
    driver = FakeDiveDriver()
    work = Work(state, tmp_path, driver, Downloads(state, tmp_path), verified)
    job = work.submit("open_app", "Uncertain", {"app": "Calculator"})
    state.transition(job.id, State.RUNNING, "Started")
    state.prepare_effect(job.id, "open_app", "Calculator", state.fingerprint(job))
    state.db.execute("UPDATE jobs SET lease_until=0 WHERE id=?", (job.id,))
    await work.tick()
    assert state.get(job.id).state == State.BLOCKED
    assert driver.opened == []
    await work.close()


async def test_collection_crash_then_march_scope(tmp_path, monkeypatch):
    path = tmp_path / "assistant.sqlite3"
    with demo_server(tmp_path, port=0) as (origin, urls):
        store = Store(path)
        downloads = Downloads(store, tmp_path, origin)
        work = Work(store, tmp_path, FakeDiveDriver(), downloads, verified)
        router = Router(work, LocalState(store), urls)
        router.command("Collect the PDFs from these tabs; while that runs, summarize the sample project notes "
                       "and remind me in 2 minutes to review them.")
        pdf_job = next(j for j in store.jobs() if j.kind == "collect")
        notes = next(j for j in store.jobs() if j.kind == "notes")
        state_before = store.get(notes.id)
        assert len(LocalState(store).reminders()) == 1
        assert "upload files" in urlopen(origin + "/index.html", timeout=2).read().decode()
        assert {job.kind for job in store.jobs()} == {"collect", "notes"}

        # Simulate process loss exactly after the first atomic write, before committing verification.
        real_verify = store.verify_effect

        class SimulatedCrash(BaseException):
            pass

        def crash(*args, **kwargs):
            raise SimulatedCrash

        monkeypatch.setattr(store, "verify_effect", crash)
        store.transition(pdf_job.id, State.RUNNING, "Downloading")
        with pytest.raises(SimulatedCrash):
            await downloads.run(store.get(pdf_job.id))
        assert (tmp_path / "collected/report-march.pdf").exists()
        assert store.effects(pdf_job.id)[0]["status"] == "pending"
        assert store.artifacts(pdf_job.id) == []
        monkeypatch.setattr(store, "verify_effect", real_verify)
        store.close()

        store = Store(path)
        local = LocalState(store)
        downloads = Downloads(store, tmp_path, origin)
        work = Work(store, tmp_path, FakeDiveDriver(), downloads, verified, workers=1)
        try:
            store.db.execute("UPDATE jobs SET lease_until=0 WHERE id=?", (pdf_job.id,))
            # Reconcile before serving status, then apply a job-specific correction.
            recovering = store.recover_expired()[0]
            await work.recover(recovering)
            router = Router(work, local, urls)
            assert "1 verified" in router.status()
            router.command("Actually, only keep the March ones.")
            assert store.get(notes.id).payload == state_before.payload
            assert store.get(notes.id).revision == state_before.revision
            await pump(work, lambda: store.get(pdf_job.id).state == State.SUCCEEDED)
            assert sorted(p.name for p in (tmp_path / "collected").glob("*.pdf")) == [
                "budget-march.pdf", "report-march.pdf",
            ]
            assert len(store.artifacts(pdf_job.id)) == 2
            assert store.get(notes.id).state == State.SUCCEEDED
            assert len(local.reminders()) == 1
        finally:
            await work.close()
            store.close()


async def test_risky_simulation_requires_approval_and_failed_tool_stays_failed(tmp_path, state):
    work = Work(state, tmp_path, FakeDiveDriver(), Downloads(state, tmp_path), verified)
    router = Router(work, LocalState(state))
    router.command("simulate message to Example: Please review.")
    router.command("summarize missing.md")
    message = next(j for j in state.jobs() if j.kind == "simulated_message")
    notes = next(j for j in state.jobs() if j.kind == "notes")
    try:
        await pump(work, lambda: state.get(message.id).state == State.APPROVAL and
                   state.get(notes.id).state == State.FAILED)
        state.approve(message.id, state.fingerprint(state.get(message.id)))
        await pump(work, lambda: state.get(message.id).state == State.SUCCEEDED)
        assert "No message was sent" in state.get(message.id).result
        assert state.get(notes.id).result is None
    finally:
        await work.close()

