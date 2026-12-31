import asyncio
import os
import socket
import sys

import pytest

from sasha.browser import public_origin
from sasha.demo import demo_server
from sasha.dive import FakeDiveDriver
from sasha.downloads import Downloads
from sasha.local import LocalState
from sasha.models import State
from sasha.router import Router
from sasha.store import Store
from sasha.work import Work


@pytest.mark.parametrize("url", ["file:///C:/secret.pdf", "http://127.0.0.1/files", "https://user:pass@example.org"])
def test_browser_requires_explicit_public_https(url):
    with pytest.raises(ValueError, match="public HTTPS"):
        public_origin(url)


def test_public_origin_rejects_private_addresses(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: [(None, None, None, None, ("127.0.0.1", 443))])
    with pytest.raises(ValueError, match="public network"):
        public_origin("https://example.org/files")


@pytest.mark.skipif(sys.platform != "win32" or os.environ.get("SASHA_TEST_LIVE_BROWSER") != "1",
                    reason="Real Edge browser smoke is opt-in")
async def test_edge_fixture_downloads_only_same_origin_pdf_links(tmp_path):
    with demo_server(tmp_path, port=0) as (origin, _):
        index = tmp_path / "fixture-site/index.html"
        index.write_text(index.read_text(encoding="utf-8") + '''
            <a href="http://127.0.0.1:1/off-origin.pdf">out of scope</a>
            <script>document.title = "script content";</script>
            <a href="file:///C:/secret.pdf">local file</a>
        ''', encoding="utf-8")
        store = Store(tmp_path / "state.sqlite3")
        work = Work(store, tmp_path, FakeDiveDriver(), Downloads(store, tmp_path, origin), None)
        try:
            Router(work, LocalState(store)).command(f"collect PDFs from {origin}/index.html")
            job = store.jobs()[0]
            async with asyncio.timeout(35):
                while store.get(job.id).state not in {State.SUCCEEDED, State.FAILED, State.BLOCKED}:
                    await work.tick()
                    await asyncio.sleep(0.02)
            completed = store.get(job.id)
            assert completed.state == State.SUCCEEDED, completed.next_step
            assert len(store.artifacts(job.id)) == 3
            assert not (tmp_path / "collected/secret.pdf").exists()
            assert not (tmp_path / "collected/off-origin.pdf").exists()
        finally:
            await work.close()
            store.close()

