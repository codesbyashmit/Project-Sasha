from sasha.config import Settings
from sasha.dive import FakeDiveDriver
from sasha.downloads import Downloads
from sasha.local import LocalState
from sasha.router import Router
from sasha.store import Store
from sasha.work import Work


def test_retention_is_opt_in_and_capture_indicators_start_off(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from sasha.ui import Hud

    app = QApplication.instance() or QApplication([])
    store = Store(tmp_path / "state.sqlite3")
    local = LocalState(store)
    settings = Settings(workspace=tmp_path, data_dir=tmp_path, dive_exe=tmp_path / "fake.exe")
    work = Work(store, tmp_path, FakeDiveDriver(), Downloads(store, tmp_path), None)
    hud = Hud(app, settings, Router(work, local))
    try:
        assert hud.capture.text() == "Mic off · Screen off"
        assert not hud.save_transcripts.isChecked()
        hud.retain_turn("You", "Do not store")
        assert local.recent_turns() == []
        hud.save_transcripts.setChecked(True)
        for i in range(42):
            hud.retain_turn("You", f"Turn {i}: Bearer example-secret")
        assert len(local.recent_turns()) == 40
        assert "example-secret" not in local.recent_turns()[0]["text"]
        hud.clear_conversation()
        assert local.recent_turns() == []
        assert not list(tmp_path.glob("*.jpg"))
        assert not list(tmp_path.glob("*.wav"))
    finally:
        hud.timer.stop()
        hud.hotkeys.close()
        hud._closing = True
        hud.close()
        store.close()

