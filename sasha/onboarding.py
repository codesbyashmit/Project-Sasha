import asyncio
import os
import sqlite3
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QPlainTextEdit, QPushButton, QVBoxLayout, QWizard, QWizardPage, QWidget,
)

from . import startup
from .config import Settings
from .credentials import Credentials
from .local import LocalState
from .profile import Profile
from .store import Store
from .wake import WakeError, listen_once

NOTE_KEY = "setup note"


def save_setup(store: Store, credentials: Credentials, profile: Profile, note: str,
               new_key: str, clear_key: bool, set_startup: Callable[[bool], None] = startup.set_enabled,
               previous_workspace: Path | None = None) -> None:
    if previous_workspace is not None and profile.workspace != previous_workspace:
        pending = store.db.execute(
            "SELECT 1 FROM jobs WHERE kind IN ('collect','collect_page','notes') "
            "AND state NOT IN ('succeeded','cancelled') LIMIT 1"
        ).fetchone()
        if pending:
            raise ValueError("Finish or cancel existing file jobs before changing the workspace.")
    profile.workspace.mkdir(parents=True, exist_ok=True)
    local = LocalState(store)
    if new_key and (len(new_key.encode("utf-8")) > 512 or any(c.isspace() for c in new_key)):
        raise ValueError("Paste a single API key without whitespace.")
    previous = Profile.read(store)
    previous_key = credentials.read() if new_key or clear_key else None
    key_changed = startup_changed = False
    try:
        with store.write():
            if note:
                local.remember("", NOTE_KEY, note)
            else:
                local.forget("", NOTE_KEY)
            profile.save(store)
            if new_key:
                credentials.write(new_key)
                key_changed = True
            elif clear_key:
                credentials.delete()
                key_changed = True
            set_startup(profile.start_at_sign_in)
            startup_changed = True
    except Exception:
        if startup_changed:
            with suppress(OSError):
                set_startup(previous.start_at_sign_in if previous else False)
        if key_changed:
            with suppress(OSError):
                if previous_key is None:
                    credentials.delete()
                else:
                    credentials.write(previous_key)
        raise


class Onboarding(QWizard):
    def __init__(self, settings: Settings, store: Store, credentials: Credentials,
                 profile: Profile | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.settings, self.store, self.credentials = settings, store, credentials
        self.saved: Profile | None = None
        self.test_task: asyncio.Task | None = None
        self.setWindowTitle("Set up Sasha")
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.setOption(QWizard.WizardOption.NoBackButtonOnStartPage)
        self.setButtonText(QWizard.WizardButton.FinishButton, "Save setup")
        self.setButtonText(QWizard.WizardButton.CancelButton, "Set up later" if profile is None else "Cancel")
        self.setMinimumSize(680, 430)
        self.resize(750, 460)
        self.setStyleSheet("""
            QWizard, QWizardPage, QWidget { background: #191519; color: #f6ecef; }
            QLabel { color: #e3d5db; }
            QLineEdit, QPlainTextEdit { background: #261e26; border: 1px solid #55424d;
                                         border-radius: 5px; padding: 8px; }
            QPushButton { background: #342832; border: 1px solid #654a58;
                          border-radius: 5px; padding: 8px 14px; }
            QPushButton:default, QPushButton:hover { background: #9c182e; }
            QPushButton:disabled { color: #8c7c85; background: #282027; }
            QCheckBox { spacing: 8px; }
            QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #8d7785;
                                   border-radius: 4px; background: #261e26; }
            QCheckBox::indicator:checked { width: 12px; height: 12px; border: 3px solid #f2cbd5;
                                           background: #ab2443; }
            QCheckBox::indicator:disabled { border-color: #51444e; background: #251c24; }
        """)
        defaults = profile or Profile(workspace=settings.workspace, voice=settings.voice, live_model=settings.live_model)
        self._workspace_page(defaults)
        self._voice_page(defaults)
        self._wake_page(defaults)
        self._review_page()
        self.currentIdChanged.connect(self._refresh_review)
        self.finished.connect(self._stop_test)

    @staticmethod
    def _label(text: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        return label

    def _page(self, title: str, subtitle: str) -> tuple[QWizardPage, QFormLayout]:
        page = QWizardPage()
        page.setTitle(title)
        page.setSubTitle(subtitle)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(22, 14, 22, 14)
        form = QFormLayout()
        form.setVerticalSpacing(12)
        outer.addLayout(form)
        outer.addStretch()
        self.addPage(page)
        return page, form

    def _workspace_page(self, defaults: Profile) -> None:
        _, form = self._page("Your workspace", "Choose where Sasha should work and what it should remember.")
        self.name = QLineEdit(defaults.display_name)
        self.name.setMaxLength(60)
        self.name.setPlaceholderText("Optional")
        form.addRow("Preferred name", self.name)
        self.workspace = QLineEdit(str(defaults.workspace))
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.workspace, 1)
        row.addWidget(browse)
        form.addRow("Workspace", row)
        override = os.environ.get("SASHA_WORKSPACE")
        if override:
            self.workspace.setText(str(self.settings.workspace))
            self.workspace.setReadOnly(True)
            browse.setEnabled(False)
            form.addRow(self._label("The SASHA_WORKSPACE environment setting controls this folder."))
        self.note = QPlainTextEdit(LocalState(self.store).preference("", NOTE_KEY) or "")
        self.note.setPlaceholderText("Optional project context or a preference Sasha should remember")
        self.note.setMaximumHeight(100)
        form.addRow("What to remember", self.note)
        form.addRow(self._label("Your note stays on this PC. You can edit or remove it later in Memory."))

    def _voice_page(self, defaults: Profile) -> None:
        _, form = self._page("Voice and screen", "Connect Gemini Live if you want spoken conversations or screen sharing.")
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setMaxLength(512)
        stored = self.credentials.read() is not None
        self.key.setPlaceholderText("Saved key available" if stored else "Optional Gemini API key")
        form.addRow("Gemini API key", self.key)
        self.clear_key = QCheckBox("Remove the saved key")
        self.clear_key.setEnabled(stored)
        self.clear_key.toggled.connect(self.key.setDisabled)
        form.addRow(self.clear_key)
        if os.environ.get("GEMINI_API_KEY"):
            form.addRow(self._label("The GEMINI_API_KEY environment setting takes precedence over the saved key."))
        self.model = QLineEdit(defaults.live_model)
        self.model.setMaxLength(100)
        self.voice = QLineEdit(defaults.voice)
        self.voice.setMaxLength(50)
        form.addRow("Live model", self.model)
        form.addRow("Voice", self.voice)
        form.addRow(self._label("API keys are stored in Windows Credential Manager. Files, reminders, and typed commands work without a key."))

    def _wake_page(self, defaults: Profile) -> None:
        _, form = self._page("Wake word and sign-in", "Choose when Sasha should listen and when it should run in the tray.")
        self.wake_enabled = QCheckBox("Listen locally for my wake phrase")
        available = self.settings.wake_exe is not None and self.settings.wake_exe.is_file()
        self.wake_enabled.setEnabled(available)
        self.wake_enabled.setChecked(available and defaults.wake_enabled)
        self.wake_phrase = QLineEdit(defaults.wake_phrase)
        self.wake_phrase.setMaxLength(48)
        self.wake_phrase.setEnabled(available)
        form.addRow(self.wake_enabled)
        form.addRow("Wake phrase", self.wake_phrase)
        self.wake_voice = QCheckBox("Start an open-mic Gemini session after the wake phrase")
        self.wake_voice.setEnabled(self.wake_enabled.isChecked())
        self.wake_enabled.toggled.connect(self.wake_voice.setEnabled)
        self.wake_voice.setChecked(available and defaults.wake_enabled and defaults.wake_voice)
        form.addRow(self.wake_voice)
        self.login = QCheckBox("Start Sasha in the tray when I sign in to Windows")
        self.login.setEnabled(startup.available())
        self.login.setChecked(startup.available() and defaults.start_at_sign_in)
        form.addRow(self.login)
        self.test = QPushButton("Test wake phrase")
        self.test.setEnabled(available)
        self.test.clicked.connect(self._test_wake)
        self.test_status = self._label("The detector uses the English Windows speech engine and operates on this PC.")
        form.addRow(self.test, self.test_status)

    def _review_page(self) -> None:
        self.review, form = self._page("Ready to start", "Review where Sasha will work and how it will listen.")
        self.summary = self._label("")
        self.error = self._label("")
        self.error.setStyleSheet("color: #ffa5b5;")
        form.addRow(self.summary)
        form.addRow(self.error)

    def _refresh_review(self, _page: int) -> None:
        if self.currentPage() is not self.review:
            return
        wake = self.wake_phrase.text().strip() if self.wake_enabled.isChecked() else "Off"
        voice = "Open mic after wake" if self.wake_enabled.isChecked() and self.wake_voice.isChecked() else "Manual"
        sign_in = "On" if self.login.isChecked() else "Off"
        self.summary.setText(f"Workspace   {self.workspace.text()}\n\n"
                             f"Wake phrase   {wake}\nVoice activation   {voice}\nStart at sign-in   {sign_in}")

    def _browse(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, "Choose your workspace", self.workspace.text())
        if selected:
            self.workspace.setText(str(Path(selected)))

    def _test_wake(self) -> None:
        self.test_task = asyncio.create_task(self._run_test())

    async def _run_test(self) -> None:
        self.test.setEnabled(False)
        self.test_status.setText("Starting the local detector…")
        try:
            phrase = Profile.valid_phrase(self.wake_phrase.text())
            async with asyncio.timeout(15):
                await listen_once(self.settings.wake_exe, phrase,
                                  lambda: self.test_status.setText(f'Say “{phrase}” now.'))
            self.test_status.setText("Wake phrase detected.")
        except TimeoutError:
            self.test_status.setText("No match. Try again or choose another phrase.")
        except (ValueError, WakeError, OSError) as exc:
            self.test_status.setText(str(exc))
        finally:
            self.test.setEnabled(True)

    def _stop_test(self, _result: int) -> None:
        if self.test_task is not None:
            self.test_task.cancel()

    def accept(self) -> None:
        try:
            workspace = self.workspace.text().strip()
            if not workspace:
                raise ValueError("Choose a workspace folder.")
            profile = Profile(
                workspace=Path(workspace).expanduser().resolve(), display_name=self.name.text().strip(),
                live_model=self.model.text().strip(), voice=self.voice.text().strip(),
                wake_enabled=self.wake_enabled.isChecked(), wake_phrase=self.wake_phrase.text(),
                wake_voice=self.wake_enabled.isChecked() and self.wake_voice.isChecked(),
                start_at_sign_in=self.login.isChecked(),
            )
            save_setup(self.store, self.credentials, profile, self.note.toPlainText().strip(),
                       self.key.text().strip(), self.clear_key.isChecked(), previous_workspace=self.settings.workspace)
        except ValueError as exc:
            self.error.setText(exc.errors()[0]["msg"] if hasattr(exc, "errors") else str(exc))
            return
        except (OSError, RuntimeError, sqlite3.Error):
            self.error.setText("Sasha could not save setup. Check workspace access and your Windows credentials.")
            return
        self.saved = profile
        self.key.clear()
        super().accept()


async def run_onboarding(settings: Settings, store: Store, credentials: Credentials,
                         profile: Profile | None = None, parent: QWidget | None = None,
                         *, preview_only: bool = False) -> Profile | None:
    wizard = Onboarding(settings, store, credentials, profile, parent)
    finished = asyncio.get_running_loop().create_future()
    wizard.finished.connect(lambda _: finished.set_result(None) if not finished.done() else None)
    wizard.open()
    if preview_only:
        QTimer.singleShot(750, wizard.reject)
    try:
        await finished
    finally:
        wizard.close()
        if wizard.test_task is not None:
            wizard.test_task.cancel()
            await asyncio.gather(wizard.test_task, return_exceptions=True)
    return wizard.saved
