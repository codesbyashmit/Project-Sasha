import asyncio
import time
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMenu, QMessageBox, QPushButton, QSystemTrayIcon, QTabWidget,
    QTextEdit, QVBoxLayout, QWidget,
)

from .capture import monitor_frame, window_frame, windows_for_capture
from .config import Settings, bundle_dir
from .credentials import Credentials
from .dive import DiveDriver
from .hotkeys import Hotkeys
from .models import State
from .onboarding import run_onboarding
from .persona import PRESETS
from .profile import Profile
from .router import Router
from .store import encode
from .voice import Voice
from .wake import WakeController


def icon() -> QIcon:
    bundled = bundle_dir()
    asset = (bundled / "branding/sasha.png" if bundled
             else Path(__file__).resolve().parents[1] / "wisperdive/assets/logo.png")
    if asset.is_file():
        return QIcon(str(asset))
    mark = QPixmap(32, 32)
    mark.fill(QColor("#9c182e"))
    return QIcon(mark)


def load_desktop_font(app: QApplication) -> None:
    packaged = bundle_dir()
    fonts = (packaged / "branding" if packaged
             else Path(__file__).resolve().parents[1] / "wisperdive/assets/fonts")
    regular = QFontDatabase.addApplicationFont(str(fonts / "Inter-Regular.ttf"))
    QFontDatabase.addApplicationFont(str(fonts / "Inter-SemiBold.ttf"))
    app.setFont(QFont("Inter" if regular >= 0 else "Segoe UI", 10))


class Hud(QWidget):
    def __init__(self, app: QApplication, settings: Settings, router: Router, *, demo: bool = False,
                 profile: Profile | None = None, credentials: Credentials | None = None):
        super().__init__()
        self.app, self.settings, self.router = app, settings, router
        self.work, self.local, self.store = router.work, router.local, router.store
        self.demo = demo
        self.profile, self.credentials = profile, credentials
        self.wake: WakeController | None = None
        self._wake_after = 0.0
        self._wake_voice = False
        self._starting_voice = False
        self._setting_up = False
        self._refreshing = False
        self._closing = False
        self._job_signature = None
        self._duplex = False
        self.setWindowTitle("Sasha")
        self.setWindowIcon(icon())
        self.resize(820, 610)
        self.setStyleSheet("""
            QWidget { background: #171419; color: #f2e9eb; font-size: 14px; }
            QPushButton, QComboBox, QLineEdit { background: #2d242b; padding: 7px; border-radius: 4px; }
            QPushButton:hover { background: #45323e; }
            QLineEdit, QListWidget, QTextEdit { border: 1px solid #4b3a44; }
            QLabel#title { font-size: 25px; font-weight: 700; }
            QPushButton#stop { background: #9c182e; font-weight: 700; }
            QPushButton:checked { background: #753447; }
        """)
        layout = QVBoxLayout(self)
        header = QLabel("Sasha")
        header.setObjectName("title")
        layout.addWidget(header)

        self.connection = QLabel("Voice off" if settings.gemini_key else "Offline · Gemini key required for voice")
        self.capture = QLabel("Mic off · Screen off")
        self.wake_status = QLabel("Wake word off")
        self.wake_status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.connection)
        layout.addWidget(self.capture)
        layout.addWidget(self.wake_status)
        self.preview = QLabel()
        self.preview.setTextFormat(Qt.TextFormat.PlainText)
        self.preview.setWordWrap(True)
        layout.addWidget(self.preview)

        self.voice = Voice(settings, self.transcript, self.router.status, self.voice_changed)
        self.voice_button = QPushButton("Start voice")
        self.voice_button.clicked.connect(lambda: asyncio.create_task(self.toggle_voice()))
        self.push = QPushButton("Hold to talk")
        self.push.pressed.connect(self.talk)
        self.push.released.connect(self.release)
        self.duplex = QPushButton("Open mic")
        self.duplex.setCheckable(True)
        self.duplex.toggled.connect(self.set_duplex)
        stop = QPushButton("Stop everything")
        stop.setObjectName("stop")
        stop.clicked.connect(self.stop)
        mute = self._button("Stop talking", self.voice.interrupt)
        share = self._button("Share one screen frame", lambda: asyncio.create_task(self.share()))
        layout.addLayout(self._row(self.voice_button, self.push, self.duplex, mute, share, stop))

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.jobs = QListWidget()
        self.job_detail = QTextEdit()
        self.job_detail.setReadOnly(True)
        self.jobs.currentItemChanged.connect(lambda *_: self.show_job())
        self._tab("Jobs", self.jobs, self._row(
            self._button("Pause", lambda: self.change(State.PAUSED)),
            self._button("Resume", lambda: self.change(State.QUEUED)),
            self._button("Cancel", lambda: self.change(State.CANCELLED)),
            self._button("Review approval", self.approve),
            self._button("Enable queue", self.enable_queue),
        ), self.job_detail)
        self.dialogue = QTextEdit()
        self.dialogue.setReadOnly(True)
        self.dialogue.document().setMaximumBlockCount(300)
        for row in self.local.recent_turns():
            self.feedback(f"{row['role']} · {row['text']}")
        self._tab("Conversation", self.dialogue)
        self.reminders = QTextEdit()
        self.reminders.setReadOnly(True)
        self._tab("Reminders", self.reminders)
        self.activity = QTextEdit()
        self.activity.setReadOnly(True)
        self._tab("Activity", self.activity)
        self.project = QLineEdit()
        self.project.setPlaceholderText("Project scope (blank means global)")
        self.project.textChanged.connect(self.select_project)
        self.memory = QListWidget()
        self.memory_key, self.memory_value = QLineEdit(), QLineEdit()
        self.memory_key.setPlaceholderText("Preference or phrase")
        self.memory_value.setPlaceholderText("Value")
        self.memory.itemClicked.connect(self.pick_memory)
        self._tab("Memory", self.project, self.memory, self._row(self.memory_key, self.memory_value),
                  self._row(self._button("Save", self.remember), self._button("Forget", self.forget),
                            self._button("Clear project memory", self.clear_project)))
        self.personality = QComboBox()
        self.personality.addItems(list(PRESETS))
        preset = self.store.db.execute("SELECT value FROM settings WHERE key='personality'").fetchone()
        self.personality.setCurrentText(preset[0] if preset else "warm")
        self.personality.currentTextChanged.connect(self.save_personality)
        self.save_transcripts = QCheckBox("Remember recent conversation locally")
        retention = self.store.db.execute("SELECT value FROM settings WHERE key='transcript_retention'").fetchone()
        self.save_transcripts.setChecked(retention is not None and retention[0] == "1")
        self.save_transcripts.toggled.connect(self.set_transcript_retention)
        self.settings_summary = QLabel()
        self.settings_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.settings_summary.setWordWrap(True)
        self._tab("Settings", self.settings_summary,
                  QLabel("Personality (applies to the next voice session)"), self.personality,
                  self.save_transcripts, self._button("Clear conversation history", self.clear_conversation))
        if credentials is not None:
            self.tabs.widget(self.tabs.count() - 1).layout().addWidget(
                self._button("Configure Sasha", lambda: asyncio.create_task(self.configure_sasha()))
            )

        self.input = QLineEdit()
        self.input.setPlaceholderText("Try “open Calculator” or “remind me in 2 minutes to review”")
        self.input.returnPressed.connect(self.enter)
        layout.addLayout(self._row(self.input, self._button("Send", self.enter)))
        self.hotkeys = Hotkeys(app, self.talk, self.release, self.stop)

        self.tray = QSystemTrayIcon(icon(), self)
        self.tray.setToolTip("Sasha")
        tray_menu = QMenu(self)
        tray_menu.addAction("Show Sasha", self.showNormal)
        tray_menu.addAction("Stop everything", self.stop)
        tray_menu.addAction("Quit", lambda: asyncio.create_task(self.quit()))
        self.tray.setContextMenu(tray_menu)
        self.tray.activated.connect(lambda reason: self.showNormal() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

        self.timer = QTimer(self)
        self.timer.setInterval(400)
        self.timer.timeout.connect(lambda: asyncio.create_task(self.refresh()))
        self.timer.start()
        self.update_settings_summary()
        self.configure_wake()
        self.refresh_memories()
        if demo:
            self.feedback("Demo active. Enter “collect the PDFs; while that runs, summarize the sample project notes "
                          "and remind me in 2 minutes to review them.”")

    @staticmethod
    def _button(title, handler):
        button = QPushButton(title)
        button.clicked.connect(handler)
        return button

    @staticmethod
    def _row(*widgets):
        row = QHBoxLayout()
        for widget in widgets:
            row.addWidget(widget)
        return row

    def _tab(self, title, *elements):
        page = QWidget()
        layout = QVBoxLayout(page)
        for element in elements:
            if isinstance(element, QHBoxLayout):
                layout.addLayout(element)
            else:
                layout.addWidget(element)
        self.tabs.addTab(page, title)

    def feedback(self, text):
        self.dialogue.moveCursor(self.dialogue.textCursor().MoveOperation.End)
        self.dialogue.insertPlainText(text + "\n")

    def enter(self):
        request = self.input.text()
        self.input.clear()
        self.feedback("You · " + request)
        self.retain_turn("You", request)
        self.submit(request)
        self.tabs.setCurrentIndex(1)

    def submit(self, request, *, spoken=False):
        try:
            response = self.router.command(request, spoken=spoken)
            if response:
                self.feedback("Sasha · " + response)
                self.retain_turn("Sasha", response)
        except ValueError as exc:
            self.feedback("Sasha · " + str(exc))

    def transcript(self, source, text, final):
        if not final:
            self.preview.setText(text)
            return
        self.preview.clear()
        if not text.strip():
            return
        self.feedback(("You" if source == "user" else "Sasha") + " · " + text)
        self.retain_turn("You" if source == "user" else "Sasha", text)
        if source == "user":
            intent = text.strip().casefold().rstrip(".!?")
            if intent in {"sasha stop talking", "sasha, stop talking"}:
                self.voice.interrupt()
            elif intent in {"sasha stop everything", "sasha, stop everything"}:
                self.stop()
            else:
                self.submit(text, spoken=True)

    def voice_changed(self, status):
        self.connection.setText(status)
        if status == "Voice connected · mic gated" and self._wake_voice:
            self._wake_voice = False
            self.duplex.setChecked(True)
        if status == "Voice off":
            self._wake_voice = False
            self.voice_button.setText("Start voice")
            self.capture.setText("Mic off · Screen off")
            if self.duplex.isChecked():
                self.duplex.setChecked(False)

    async def toggle_voice(self):
        if self.voice.task and not self.voice.task.done():
            await self.voice.stop()
            return
        await self.start_voice()

    async def start_voice(self, *, after_wake: bool = False):
        if self._starting_voice or self._setting_up or self._closing:
            return
        self._starting_voice = True
        try:
            if self.wake is not None:
                await self.wake.stop()
                self.wake_status.setText("Wake word paused during voice")
            if self._closing or (after_wake and self.work.stopped):
                return
            self._wake_voice = after_wake
            self.voice.start(self.personality.currentText())
            self.voice_button.setText("End voice")
            self.capture.setText("Mic gated · Screen off")
        except ValueError as exc:
            self.connection.setText(str(exc))
            self._wake_voice = False
        finally:
            self._starting_voice = False

    def configure_wake(self):
        if self.profile is not None and self.profile.wake_enabled and not self.demo:
            self.wake = WakeController(self.settings.wake_exe, self.profile.wake_phrase,
                                       self.wake_status.setText, self.woke)
            self.wake_status.setText("Wake word paused" if self.work.stopped else "Starting local wake detection")
        else:
            self.wake = None
            self.wake_status.setText("Wake word off")

    def woke(self):
        if self.work.stopped or self._closing or self._setting_up:
            return
        self._wake_after = time.monotonic() + 3
        self.wake_status.setText("Wake phrase detected")
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if self.profile is not None and self.profile.wake_voice and self.settings.gemini_key:
            asyncio.create_task(self.start_voice(after_wake=True))
        else:
            self.input.setFocus()

    def update_settings_summary(self):
        name = f"{self.profile.display_name}\n" if self.profile and self.profile.display_name else ""
        self.settings_summary.setText(
            f"{name}Workspace · {self.settings.workspace}\nModel · {self.settings.live_model}\n"
            f"Voice · {self.settings.voice}\nCtrl+Alt+F9 · Hold to talk\nCtrl+Alt+F12 · Stop everything"
        )

    async def configure_sasha(self):
        if self._setting_up or self._closing or self.credentials is None:
            return
        self._setting_up = True
        try:
            if self.wake is not None:
                await self.wake.stop()
                self.wake_status.setText("Wake word paused during setup")
            await self.voice.stop()
            profile = await run_onboarding(self.settings, self.store, self.credentials, self.profile, self)
            if profile is not None:
                self.profile = profile
                self.settings = Settings.load(profile, self.credentials.read())
                self.work.root = self.work.downloads.root = self.settings.workspace
                self.work.desktop = DiveDriver(self.settings.dive_exe)
                self.voice.settings = self.settings
                self.connection.setText("Voice off" if self.settings.gemini_key else "Offline · configure Gemini for voice")
                self.update_settings_summary()
                self.refresh_memories()
                self.configure_wake()
        finally:
            self._setting_up = False

    def talk(self):
        if self.voice.ready:
            self.voice.listen(True, push=True)
            self.capture.setText("Mic streaming · Screen off")
        else:
            self.connection.setText("Start voice and wait for the connection before speaking.")

    def release(self):
        self.voice.listen(self._duplex)
        if self.voice.ready:
            self.capture.setText(("Mic streaming" if self._duplex else "Mic gated") + " · Screen off")

    def set_duplex(self, enabled):
        if enabled and not self.voice.ready:
            self.duplex.setChecked(False)
            return
        self._duplex = enabled
        self.release()

    async def share(self):
        if not self.voice.ready:
            self.feedback("Start voice before sending a frame.")
            return
        screens = self.app.screens()
        if not screens:
            self.feedback("No display is available.")
            return
        names = [f"{index + 1}. {screen.name()}" for index, screen in enumerate(screens)]
        windows = windows_for_capture()
        choices = [f"Display {name}" for name in names] + [
            f"Window {index + 1}. {target.title[:100]}" for index, target in enumerate(windows)
        ]
        source = QInputDialog(self)
        source.setWindowTitle("Select a screen source")
        source.setLabelText("Choose a display or window to preview.")
        source.setComboBoxItems(choices)
        if await self.wait_dialog(source):
            selected = source.textValue()
            self.capture.setText("Capturing a local preview")
            await asyncio.sleep(0.15)
            try:
                index = choices.index(selected)
                jpeg = (monitor_frame(screens[index]) if index < len(screens)
                        else window_frame(self.app.primaryScreen(), windows[index - len(screens)]))
                self.capture.setText("Screen preview · waiting for approval")
                if await self.confirm_frame(jpeg):
                    self.capture.setText("Sending screen frame to Gemini")
                    await self.voice.share(jpeg)
                    self.feedback("Sent one screen frame to Gemini.")
            except Exception as exc:
                self.feedback(f"Screen share failed ({type(exc).__name__}).")
            finally:
                self.release()

    async def confirm_frame(self, jpeg: bytes) -> bool:
        dialog = QDialog(self)
        dialog.setWindowTitle("Share this frame with Gemini?")
        layout = QVBoxLayout(dialog)
        preview = QLabel()
        picture = QPixmap()
        if not picture.loadFromData(jpeg, "JPEG"):
            return False
        preview.setPixmap(picture.scaled(760, 480, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(preview)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        approve = buttons.button(QDialogButtonBox.StandardButton.Ok)
        approve.setText("Send this frame")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setDefault(True)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        return await self.wait_dialog(dialog)

    @staticmethod
    async def wait_dialog(dialog: QDialog) -> bool:
        finished = asyncio.get_running_loop().create_future()
        dialog.finished.connect(lambda code: finished.set_result(code) if not finished.done() else None)
        dialog.open()
        try:
            return await finished == QDialog.DialogCode.Accepted
        finally:
            dialog.close()

    def stop(self):
        self.work.stop()
        self.voice.interrupt()
        self.duplex.setChecked(False)
        asyncio.create_task(self.voice.stop())
        if self.wake is not None:
            asyncio.create_task(self.wake.stop())
            self.wake_status.setText("Wake word paused · enable the queue to resume")
        self.feedback("Stopped automation and voice. Enable the queue to run new jobs.")

    def enable_queue(self):
        self.work.enable()
        self.feedback("Job queue enabled.")

    def save_personality(self, preset):
        self.store.db.execute("INSERT OR REPLACE INTO settings VALUES ('personality',?)", (preset,))

    def retain_turn(self, role, text):
        if self.save_transcripts.isChecked():
            self.local.remember_turn(role, text)

    def set_transcript_retention(self, enabled):
        self.store.db.execute("INSERT OR REPLACE INTO settings VALUES ('transcript_retention',?)", (str(int(enabled)),))

    def clear_conversation(self):
        self.local.forget_conversation()
        self.dialogue.clear()

    def selected_job(self):
        item = self.jobs.currentItem()
        return self.store.get(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def change(self, state):
        if job := self.selected_job():
            try:
                self.work.change(job.id, state)
            except ValueError as exc:
                self.feedback(str(exc))

    def approve(self):
        job = self.selected_job()
        if job is None or job.state != State.APPROVAL:
            self.feedback("Select a job waiting for approval.")
            return
        fp = self.store.fingerprint(job)
        box = QMessageBox(QMessageBox.Icon.Question, "Approve simulation",
                          "Record this exact simulated message?", QMessageBox.StandardButton.Yes |
                          QMessageBox.StandardButton.No, self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setInformativeText(encode(job.payload))
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() == QMessageBox.StandardButton.Yes:
            try:
                self.store.approve(job.id, fp)
            except ValueError as exc:
                self.feedback(str(exc))

    def show_job(self):
        job = self.selected_job()
        if job is None:
            self.job_detail.clear()
            return
        artifacts = self.store.artifacts(job.id)
        self.job_detail.setPlainText("\n".join(filter(None, [
            job.title, job.state.value, job.next_step, job.result,
            ("Verified files\n" + "\n".join(artifacts)) if artifacts else None,
        ])))

    def refresh_memories(self):
        self.memory.clear()
        for row in self.local.memories(self.project.text()):
            item = QListWidgetItem(f"{row['key']} · {row['value']}")
            item.setData(Qt.ItemDataRole.UserRole, (row["key"], row["value"]))
            self.memory.addItem(item)

    def select_project(self, name):
        self.router.project = name
        self.refresh_memories()

    def pick_memory(self, item):
        key, value = item.data(Qt.ItemDataRole.UserRole)
        self.memory_key.setText(key)
        self.memory_value.setText(value)

    def remember(self):
        try:
            self.local.remember(self.project.text(), self.memory_key.text(), self.memory_value.text())
            self.refresh_memories()
        except ValueError as exc:
            QMessageBox.warning(self, "Memory", str(exc))

    def forget(self):
        self.local.forget(self.project.text(), self.memory_key.text())
        self.refresh_memories()

    def clear_project(self):
        project = self.project.text().strip()
        if not project:
            QMessageBox.information(self, "Memory", "Enter a project scope first.")
            return
        box = QMessageBox(QMessageBox.Icon.Question, "Clear project memory",
                          f"Remove saved memories for {project}?",
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() == QMessageBox.StandardButton.Yes:
            self.local.clear_project(project)
            self.refresh_memories()

    async def refresh(self):
        if self._refreshing or self._closing:
            return
        self._refreshing = True
        try:
            voice_idle = self.voice.task is None or self.voice.task.done()
            if (self.wake is not None and not self.work.stopped and voice_idle and not self._setting_up
                    and not self._starting_voice and time.monotonic() >= self._wake_after):
                self.wake.start()
            await self.work.tick()
            rows = self.work.store.jobs()
            signature = [(job.id, job.state, job.updated, job.revision) for job in rows]
            if signature != self._job_signature:
                last = self.jobs.currentItem()
                chosen = last.data(Qt.ItemDataRole.UserRole) if last else None
                self.jobs.blockSignals(True)
                self.jobs.clear()
                for job in rows:
                    item = QListWidgetItem(f"{job.title} · {job.state}")
                    item.setData(Qt.ItemDataRole.UserRole, job.id)
                    self.jobs.addItem(item)
                    if job.id == chosen:
                        self.jobs.setCurrentItem(item)
                if self.jobs.currentRow() < 0 and rows:
                    self.jobs.setCurrentRow(0)
                self.jobs.blockSignals(False)
                self.show_job()
                self._job_signature = signature
            for row in self.local.claim_due():
                self.tray.showMessage("Sasha reminder", row["text"])
                self.feedback("Reminder due · " + row["text"])
            reminder_text = []
            for row in self.local.reminders():
                with suppress(ValueError, KeyError):
                    time = datetime.fromtimestamp(row["due"], ZoneInfo(row["timezone"]))
                    state = "Due" if row["fired"] is not None else "Scheduled"
                    reminder_text.append(f"{state} · {time:%b %d %I:%M %p %Z} · {row['text']}")
            reminders = "\n".join(reminder_text)
            if self.reminders.toPlainText() != reminders:
                self.reminders.setPlainText(reminders)
            timeline = "\n".join(f"{r['event']} · {r['detail']}" for r in self.store.timeline())
            if self.activity.toPlainText() != timeline:
                self.activity.setPlainText(timeline)
        finally:
            self._refreshing = False

    def closeEvent(self, event):
        if self._closing:
            event.accept()
            return
        event.ignore()
        if self.tray.isVisible():
            self.hide()
        else:
            asyncio.create_task(self.quit())

    async def quit(self):
        if self._closing:
            return
        self._closing = True
        self.timer.stop()
        if self.wake is not None:
            await self.wake.stop()
        await self.voice.stop()
        await self.work.close()
        self.hotkeys.close()
        self.tray.hide()
        self.app.exit(0)
