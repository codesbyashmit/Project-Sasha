import json

from sasha.audio import Audio, Playback
from sasha.config import Settings
from sasha.models import State
from sasha.store import Store
from sasha.voice import Voice, handshake


def test_barge_in_clears_audio_but_leaves_job_running(tmp_path):
    store = Store(tmp_path / "state.sqlite3")
    job = store.create("notes", "Still working", {"path": "notes.md"})
    store.transition(job.id, State.RUNNING, "Working")
    settings = Settings(workspace=tmp_path, data_dir=tmp_path, dive_exe=tmp_path / "fake.exe")
    voice = Voice(settings, lambda *_: None, lambda: "", lambda *_: None)
    voice.audio.playback.append(b"\x01\x02" * 100)
    voice.interrupt()
    assert voice.audio.playback.take(20) == bytes(20)
    assert store.get(job.id).state == State.RUNNING
    store.close()


def test_audio_buffer_is_bounded_and_gated_by_default():
    audio = Audio()
    assert not audio.record
    assert audio.frame() == bytes(3200)
    playback = Playback()
    for _ in range(20):
        playback.append(bytes(6000))
    assert len(playback.data) == 48_000


async def test_reconnect_preserves_job_identity(tmp_path):
    class Socket:
        async def __aiter__(self):
            yield json.dumps({"event_type": "interaction.requires_reconnection"})

    store = Store(tmp_path / "state.sqlite3")
    job = store.create("notes", "One", {"path": "notes.md"})
    settings = Settings(workspace=tmp_path, data_dir=tmp_path, dive_exe=tmp_path / "fake.exe")
    voice = Voice(settings, lambda *_: None, lambda: "", lambda *_: None)
    assert await voice._receive(Socket()) is True
    assert handshake(settings, "warm", "interaction-123")["id"] == "interaction-123"
    assert handshake(settings, "warm")["store"] is False
    assert [stored.id for stored in store.jobs()] == [job.id]
    store.close()

