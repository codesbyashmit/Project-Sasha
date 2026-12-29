import asyncio
import json
import subprocess
import sys

from sasha.demo import demo_server
from sasha.dive import FakeDiveDriver
from sasha.downloads import Downloads
from sasha.models import State
from sasha.store import Store
from sasha.work import Work

CRASH_WORKER = """
import asyncio, json, os, sys
from pathlib import Path
from sasha.downloads import Downloads
from sasha.models import State
from sasha.store import Store

root, origin, urls = json.loads(sys.argv[1])
root = Path(root)
store = Store(root / 'test.sqlite3')
job = store.create('collect', 'Crash case', {'urls': urls, 'folder': 'out'})
job = store.transition(job.id, State.RUNNING, 'Download')
store.verify_effect = lambda *args, **kwargs: os._exit(91)
asyncio.run(Downloads(store, root, origin).run(job))
"""


async def test_worker_process_exit_after_publishing_reconciles_on_restart(tmp_path):
    with demo_server(tmp_path, port=0) as (origin, urls):
        child = await asyncio.to_thread(
            subprocess.run, [sys.executable, "-c", CRASH_WORKER, json.dumps([str(tmp_path), origin, urls[:1]])],
            capture_output=True, text=True, timeout=15,
        )
        assert child.returncode == 91, child.stderr
        store = Store(tmp_path / "test.sqlite3")
        work = Work(store, tmp_path, FakeDiveDriver(), Downloads(store, tmp_path, origin), None)
        try:
            job = store.jobs()[0]
            assert job.state == State.RUNNING
            assert store.artifacts(job.id) == []
            store.db.execute("UPDATE jobs SET lease_until=0 WHERE id=?", (job.id,))
            async with asyncio.timeout(5):
                while store.get(job.id).state != State.SUCCEEDED:
                    await work.tick()
                    await asyncio.sleep(0.01)
            assert len(store.artifacts(job.id)) == 1
            assert len(list((tmp_path / "out").glob("*.pdf"))) == 1
            assert len(store.effects(job.id)) == 1
        finally:
            await work.close()
            store.close()

