import asyncio
import hashlib
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

from .models import CollectArgs, Job
from .policy import scoped_path
from .store import Store

MAX_PDF_BYTES = 8 * 1024 * 1024


class ReviewRequired(ValueError):
    """A recorded effect cannot be verified safely."""


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Redirects are disabled for demo downloads.")


def source_name(url: str, origin: str | None) -> str:
    parsed = urlsplit(url)
    if origin is None or f"{parsed.scheme}://{parsed.netloc}" != origin:
        raise ValueError("The source is outside this job's authorized origin.")
    filename = parsed.path.rsplit("/", 1)[-1]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,120}\.pdf", filename, re.I):
        raise ValueError("Expected a named PDF on the authorized source.")
    return filename


def fetch_pdf(url: str) -> bytes:
    with build_opener(ProxyHandler({}), NoRedirects()).open(url, timeout=5) as response:
        data = response.read(MAX_PDF_BYTES + 1)
    if not data.startswith(b"%PDF-") or len(data) > MAX_PDF_BYTES:
        raise ValueError("The server returned an invalid or oversized PDF.")
    return data


def file_matches(path: Path, fingerprint: str) -> bool:
    if not path.is_file() or path.stat().st_size > MAX_PDF_BYTES:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == fingerprint


def publish_without_overwrite(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".sasha-", delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.link(staged, target)
        finally:
            staged.unlink(missing_ok=True)


class Downloads:
    def __init__(self, store: Store, root: Path, origin: str | None = None):
        self.store, self.root, self.origin = store, root, origin

    def reconcile(self, job_id: str) -> None:
        for effect in self.store.effects(job_id):
            path = scoped_path(self.root, effect["target"])
            if path.exists() and file_matches(path, effect["fingerprint"]):
                if effect["status"] != "verified":
                    self.store.verify_effect(job_id, effect["key"], artifact=True)
            elif path.exists() or effect["status"] == "verified":
                raise ReviewRequired(f"Checkpoint differs from disk: {effect['target']}")

    async def run(self, job: Job, discovered_urls: list[str] | None = None) -> str:
        args = self.collection_args(job, discovered_urls)
        entries = {url: source_name(url, self.origin) for url in args.urls}
        if len({name.casefold() for name in entries.values()}) != len(entries):
            raise ValueError("Multiple PDF URLs use the same filename.")
        self.reconcile(job.id)
        for url, name in entries.items():
            live = self.store.get(job.id)
            current = self.collection_args(live, discovered_urls)
            if current.month == "march" and not re.search(r"(?:^|[-_])march(?:[-_.]|$)", name, re.I):
                continue
            relative = str(Path(current.folder) / name)
            target = scoped_path(self.root, relative)
            key = target.relative_to(self.root.resolve()).as_posix()
            old = next((row for row in self.store.effects(job.id) if row["key"] == key), None)
            if old and old["status"] == "verified":
                continue
            if target.exists():
                raise ReviewRequired(f"Existing file needs review: {key}")
            self.store.progress(job.id, f"Fetching {name}")
            data = await asyncio.to_thread(fetch_pdf, url)
            live = self.store.get(job.id)
            if live.state.value != "running":
                raise asyncio.CancelledError
            current = self.collection_args(live, discovered_urls)
            if current.month == "march" and not re.search(r"(?:^|[-_])march(?:[-_.]|$)", name, re.I):
                continue
            target = scoped_path(self.root, relative)
            fingerprint = hashlib.sha256(data).hexdigest()
            if old is not None and old["fingerprint"] != fingerprint:
                raise ReviewRequired(f"Source content changed after the checkpoint: {key}")
            if old is None:
                self.store.prepare_effect(job.id, key, relative, fingerprint)
            try:
                publish_without_overwrite(target, data)
            except FileExistsError as exc:
                raise ReviewRequired(f"Another process created {key}.") from exc
            if not file_matches(target, fingerprint):
                raise ReviewRequired(f"Could not verify {key} after writing.")
            self.store.verify_effect(job.id, key, artifact=True)
        artifacts = self.store.artifacts(job.id)
        return f"Verified {len(artifacts)} PDF(s)." if artifacts else "No PDFs matched the current scope."

    @staticmethod
    def collection_args(job: Job, discovered_urls: list[str] | None) -> CollectArgs:
        if discovered_urls is None:
            return CollectArgs.model_validate(job.payload)
        return CollectArgs(urls=discovered_urls, folder=job.payload["folder"], month=job.payload.get("month"))

