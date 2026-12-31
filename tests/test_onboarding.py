from pathlib import Path

import pytest

from sasha.config import Settings
from sasha.local import LocalState
from sasha.onboarding import NOTE_KEY, Onboarding, save_setup
from sasha.profile import Profile
from sasha.store import Store


class KeyVault:
    value: str | None = None

    def read(self):
        return self.value

    def write(self, value: str):
        self.value = value

    def delete(self):
        self.value = None


def test_first_run_keeps_preferences_and_credentials_separate(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in ("SASHA_WORKSPACE", "SASHA_LIVE_MODEL", "SASHA_VOICE", "GEMINI_API_KEY"):
        monkeypatch.delenv(key, raising=False)

    store = Store(tmp_path / "state.sqlite3")
    profile = Profile(workspace=tmp_path / "research", display_name="Ash",
                      wake_enabled=True, wake_phrase="Hello Sasha", start_at_sign_in=True)
    vault = KeyVault()
    startup = []
    try:
        save_setup(store, vault, profile, "Review the agenda before meetings.", "test-key", False,
                   set_startup=startup.append)
        assert vault.value == "test-key"
        assert startup == [True]
        assert profile.workspace.is_dir()
        assert all(b"test-key" not in file.read_bytes() for file in tmp_path.glob("state.sqlite3*"))
    finally:
        store.close()

    store = Store(tmp_path / "state.sqlite3")
    try:
        restored = Profile.read(store)
        assert restored == profile
        assert LocalState(store).preference("", NOTE_KEY) == "Review the agenda before meetings."
        assert Settings.load(restored, vault.value).workspace == profile.workspace
        save_setup(store, vault, profile, "", "", True, set_startup=startup.append)
        assert vault.value is None
        assert LocalState(store).preference("", NOTE_KEY) is None
    finally:
        store.close()


def test_workspace_change_requires_resolving_existing_file_jobs(tmp_path):
    store = Store(tmp_path / "state.sqlite3")
    try:
        store.create("notes", "Read notes", {"path": "notes.md"})
        with pytest.raises(ValueError, match="existing file jobs"):
            save_setup(store, KeyVault(), Profile(workspace=tmp_path / "other"), "", "", False,
                       set_startup=lambda _: None, previous_workspace=tmp_path)
    finally:
        store.close()


def test_frozen_engine_is_found_outside_the_workspace(tmp_path, monkeypatch):
    import sys

    root = tmp_path / "resources"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(root), raising=False)
    monkeypatch.delenv("SASHA_DIVE_EXE", raising=False)
    settings = Settings.load(Profile(workspace=Path(tmp_path) / "other"))
    assert settings.dive_exe == root / "engine/wisperdive.exe"
    assert settings.wake_exe == root / "engine/SashaWake.exe"


def test_failed_sign_in_update_restores_saved_key(tmp_path):
    store = Store(tmp_path / "state.sqlite3")
    profile = Profile(workspace=tmp_path, display_name="Original")
    vault = KeyVault()
    vault.write("old-key")
    profile.save(store)
    try:
        def rejected(_):
            raise OSError("Registry access failed")

        with pytest.raises(OSError, match="Registry"):
            save_setup(store, vault, profile.model_copy(update={"display_name": "Updated"}),
                       "A new note", "new-key", False, set_startup=rejected)
        assert Profile.read(store) == profile
        assert vault.value == "old-key"
        assert LocalState(store).preference("", NOTE_KEY) is None
    finally:
        store.close()


def test_wizard_saves_its_fields_and_returns_the_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.delenv("SASHA_WORKSPACE", raising=False)
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    store = Store(tmp_path / "state.sqlite3")
    workspace = tmp_path / "workspace"
    wake = tmp_path / "SashaWake.exe"
    wake.touch()
    settings = Settings(workspace=workspace, data_dir=tmp_path, dive_exe=tmp_path / "wisperdive.exe", wake_exe=wake)
    wizard = Onboarding(settings, store, KeyVault())
    try:
        wizard.show()
        app.processEvents()
        wizard.name.setText("Morgan")
        wizard.note.setPlainText("Start with the weekly planning notes.")
        wizard.next()
        wizard.next()
        wizard.wake_enabled.setChecked(True)
        wizard.wake_phrase.setText("Hello Sasha")
        wizard.next()
        wizard.accept()
        assert wizard.saved == Profile.read(store)
        assert wizard.saved.display_name == "Morgan"
        assert wizard.saved.wake_phrase == "Hello Sasha"
        assert LocalState(store).preference("", NOTE_KEY) == "Start with the weekly planning notes."
    finally:
        wizard.close()
        store.close()
