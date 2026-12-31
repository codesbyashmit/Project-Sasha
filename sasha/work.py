import asyncio
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path

from .browser import links_from_page
from .dive import DesktopDriver
from .downloads import Downloads, ReviewRequired
from .models import Job, State
from .policy import requires_approval, scoped_path, validate
from .resources import PathResources
from .store import Store

logger = logging.getLogger(__name__)
COLLECTIONS = {"collect", "collect_page"}


def summarize(path: Path) -> str:
    if path.suffix.lower() not in {".txt", ".md"}:
        raise ValueError("Select a Markdown or text notes file.")
    with path.open("rb") as stream:
        raw = stream.read(64 * 1024 + 1)
    if len(raw) > 64 * 1024:
        raise ValueError("Keep notes under 64 KiB for local summaries.")
    lines = [line.strip()[:220] for line in raw.decode("utf-8").splitlines() if line.strip()]
    highlights = [line.strip("#- ") for line in lines if line.startswith(("#", "-", "*"))]
    return "Extract from notes:\n" + "\n".join((highlights or lines)[:8])


class Work:
    def __init__(self, store: Store, root: Path, desktop: DesktopDriver, downloads: Downloads,
                 verify_app: Callable[[str], Awaitable[bool]], *, workers: int = 3):
        self.store, self.root, self.desktop, self.downloads = store, root, desktop, downloads
        self.verify_app = verify_app
        self.workers = max(1, min(workers, 8))
        self.running: dict[str, asyncio.Task] = {}
        self.global_input = asyncio.Lock()
        self.paths = PathResources()
        self.stopped = self.store.db.execute("SELECT 1 FROM settings WHERE key='queue_stopped'").fetchone() is not None

    def submit(self, kind: str, title: str, payload: dict) -> Job:
        return self.store.create(kind, title, validate(kind, payload))

    async def tick(self) -> None:
        for job in self.store.recover_expired(frozenset(self.running)):
            await self.recover(job)
        if self.stopped:
            return
        for job in self.store.jobs(State.QUEUED):
            if len(self.running) >= self.workers:
                break
            if job.id not in self.running:
                task = asyncio.create_task(self._run(job.id))
                self.running[job.id] = task
                task.add_done_callback(lambda _, job_id=job.id: self.running.pop(job_id, None))

    async def recover(self, job: Job) -> None:
        try:
            if job.kind in COLLECTIONS:
                self.downloads.reconcile(job.id)
            elif self.store.effects(job.id):
                raise ReviewRequired("A desktop or external action may already have happened. Review before continuing.")
            self.store.transition(job.id, State.QUEUED, "Reconciled checkpoints")
        except (ValueError, OSError) as exc:
            self.store.transition(job.id, State.BLOCKED, str(exc))

    async def _heartbeat(self, job_id: str) -> None:
        while True:
            await asyncio.sleep(3)
            self.store.heartbeat(job_id)

    async def _run(self, job_id: str) -> None:
        heartbeat = None
        try:
            job = self.store.transition(job_id, State.RUNNING, "Starting")
            heartbeat = asyncio.create_task(self._heartbeat(job_id))
            if requires_approval(job.kind) and not self.store.approved(job):
                self.store.transition(job_id, State.APPROVAL, "Review the exact simulated message")
                return
            async with asyncio.timeout(90):
                result = await self._execute(job)
            self.store.transition(job_id, State.SUCCEEDED, "Completed", result=result)
        except asyncio.CancelledError:
            if self.store.get(job_id).state == State.RUNNING:
                self.store.transition(job_id, State.RECOVERING, "Worker stopped before completing")
            raise
        except Exception as exc:
            logger.warning("Job execution failed", extra={"job_id": job_id, "error_type": type(exc).__name__})
            detail = str(exc) if isinstance(exc, (ValueError, FileNotFoundError)) else type(exc).__name__
            uncertain = isinstance(exc, ReviewRequired) or any(
                row["status"] == "pending" for row in self.store.effects(job_id)
            )
            if self.store.get(job_id).state == State.RUNNING:
                self.store.transition(job_id, State.BLOCKED if uncertain else State.FAILED, detail[:400])
        finally:
            if heartbeat is not None:
                heartbeat.cancel()
                await asyncio.gather(heartbeat, return_exceptions=True)

    async def _execute(self, job: Job) -> str:
        if job.kind == "notes":
            self.store.progress(job.id, "Reading local notes")
            path = scoped_path(self.root, job.payload["path"])
            async with self.paths.hold(path):
                return await asyncio.to_thread(summarize, path)
        if job.kind == "collect":
            async with self.paths.hold(scoped_path(self.root, job.payload["folder"])):
                return await self.downloads.run(self.store.get(job.id))
        if job.kind == "collect_page":
            self.store.progress(job.id, "Discovering same-origin PDF links")
            origin, urls = await links_from_page(job.payload["url"], demo_origin=self.downloads.origin)
            if not urls:
                return "No matching PDF links found on the selected page."
            async with self.paths.hold(scoped_path(self.root, job.payload["folder"])):
                return await Downloads(self.store, self.root, origin).run(self.store.get(job.id), urls)
        if job.kind == "simulated_message":
            return "Approved simulation recorded. No message was sent."
        if job.kind == "open_app":
            async with self.global_input:
                app = job.payload["app"]
                if "desktop_act" not in await self.desktop.capabilities():
                    raise ValueError("This WisperDive build cannot perform desktop actions.")
                self.store.progress(job.id, f"Opening {app} through WisperDive")
                self.store.prepare_effect(job.id, "open_app", app, self.store.fingerprint(job))
                await self.desktop.open_app(app)
                if not await self.verify_app(app):
                    raise ReviewRequired(f"WisperDive replied, but the {app} window could not be verified.")
                self.store.verify_effect(job.id, "open_app")
                return f"Verified {app} has a visible window."
        raise ValueError("Unknown tool.")

    def change(self, job_id: str, state: State) -> None:
        job = self.store.get(job_id)
        if state == State.QUEUED and job.kind not in COLLECTIONS and self.store.effects(job_id):
            raise ValueError("Review the previous desktop effect and start a new job if needed.")
        if state == State.QUEUED and job.kind in COLLECTIONS:
            self.downloads.reconcile(job_id)
        self.store.transition(job_id, state, f"User requested {state}")
        if job_id in self.running and state in {State.PAUSED, State.CANCELLED}:
            self.running[job_id].cancel()

    def stop(self) -> None:
        self.stopped = True
        self.store.db.execute("INSERT OR REPLACE INTO settings VALUES ('queue_stopped','1')")
        for state in (State.QUEUED, State.RUNNING, State.PAUSED, State.APPROVAL, State.RECOVERING):
            for job in self.store.jobs(state):
                self.change(job.id, State.CANCELLED)

    def enable(self) -> None:
        self.store.db.execute("DELETE FROM settings WHERE key='queue_stopped'")
        self.stopped = False

    async def close(self) -> None:
        self.stopped = True
        pending = list(self.running.values())
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)

