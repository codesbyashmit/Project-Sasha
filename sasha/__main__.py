import argparse
import asyncio
import ctypes
import sys
from contextlib import ExitStack
from pathlib import Path

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox
from qasync import QEventLoop

from .config import Settings, bundle_dir
from .credentials import Credentials
from .demo import demo_server
from .dive import DiveDriver, FakeDiveDriver
from .downloads import Downloads
from .local import LocalState
from .logs import configure
from .onboarding import run_onboarding
from .profile import Profile
from .router import Router
from .store import Store
from .startup import mark_installed_process
from .ui import Hud, icon, load_desktop_font
from .windows import verify_window
from .work import Work


async def verify_fake(_app: str) -> bool:
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Sasha desktop assistant")
    parser.add_argument("--demo", action="store_true", help="Use local sandbox fixtures and fake desktop actions")
    parser.add_argument("--smoke-test", action="store_true", help="Launch the HUD and exit after one second")
    parser.add_argument("--setup", action="store_true", help="Open the setup wizard at startup")
    parser.add_argument("--tray", action="store_true", help="Start in the Windows tray")
    args = parser.parse_args()
    settings = Settings.load()
    packaged = bundle_dir() is not None
    if args.demo:
        demo = settings.data_dir / "demo" if packaged else Path.cwd() / ".sasha-demo"
        settings = settings.model_copy(update={"workspace": demo, "data_dir": demo / "state"})
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ProjectSasha.Sasha")
    app = QApplication([])
    app.setApplicationName("Sasha")
    app.setWindowIcon(icon())
    load_desktop_font(app)
    app.setQuitOnLastWindowClosed(False)
    lock = QLockFile(str(settings.data_dir / "sasha.lock"))
    if not lock.tryLock(0):
        if not args.smoke_test:
            QMessageBox.warning(None, "Sasha", "Sasha is already using this state directory.")
        return 1
    configure(settings.data_dir)
    loop = QEventLoop(app)
    asyncio.set_event_loop(loop)
    with ExitStack() as stack:
        stack.callback(lock.unlock)
        installed_lease = mark_installed_process()
        if installed_lease is not None:
            stack.callback(installed_lease.Close)
        store = Store(settings.data_dir / "sasha.sqlite3")
        stack.callback(store.close)
        credentials = None if args.demo else Credentials(settings.data_dir)
        profile = None if args.demo else Profile.read(store)
        if credentials is not None:
            settings = Settings.load(profile, credentials.read())
            first_run = packaged and profile is None and not args.smoke_test
            if args.setup or first_run:
                chosen = loop.run_until_complete(run_onboarding(
                    settings, store, credentials, profile, preview_only=args.smoke_test,
                ))
                if chosen is not None:
                    profile = chosen
                    settings = Settings.load(profile, credentials.read())
        origin, urls = stack.enter_context(demo_server(settings.workspace)) if args.demo else (None, [])
        # Recover immediately on startup. The instance lock proves the previous local worker is gone.
        store.db.execute("UPDATE jobs SET lease_until=0 WHERE state='running'")
        desktop = FakeDiveDriver() if args.demo else DiveDriver(settings.dive_exe)
        downloads = Downloads(store, settings.workspace, origin)
        work = Work(store, settings.workspace, desktop, downloads, verify_fake if args.demo else verify_window)
        router = Router(work, LocalState(store), urls)
        hud = Hud(app, settings, router, demo=args.demo, profile=profile, credentials=credentials)
        if not args.tray or not hud.tray.isVisible():
            hud.show()
        if args.smoke_test:
            QTimer.singleShot(1000, lambda: asyncio.create_task(hud.quit()))
        with loop:
            loop.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
