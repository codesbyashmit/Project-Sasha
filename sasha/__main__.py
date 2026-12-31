import argparse
import asyncio
import ctypes
import logging
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QApplication, QMessageBox
from qasync import QEventLoop

from .config import Settings, bundle_dir
from .credentials import Credentials
from .demo import demo_server
from .dive import DiveDriver, FakeDiveDriver
from .downloads import Downloads
from .local import LocalState
from .logs import configure
from .models import State
from .onboarding import run_onboarding
from .profile import Profile
from .router import Router
from .store import Store
from .startup import mark_installed_process
from .ui import Hud, icon, load_desktop_font
from .windows import verify_window
from .work import Work

logger = logging.getLogger(__name__)


async def verify_fake(_app: str) -> bool:
    return True


async def smoke_test(hud: Hud, origin: str | None) -> int:
    try:
        if origin is None:
            await asyncio.sleep(1)
        else:
            job = hud.work.submit("collect_page", "Bundle smoke test",
                                  {"url": f"{origin}/index.html", "folder": "collected"})
            async with asyncio.timeout(30):
                while hud.store.get(job.id).state not in {State.SUCCEEDED, State.FAILED, State.BLOCKED}:
                    await asyncio.sleep(0.1)
            outcome = hud.store.get(job.id)
            if outcome.state != State.SUCCEEDED or len(hud.store.artifacts(job.id)) != 3:
                logger.error("Bundle fixture result: %s", outcome.next_step)
                raise RuntimeError("The bundled browser did not verify all three fixture PDFs.")
        logger.info("Application smoke test passed")
        return 0
    except Exception as exc:
        logger.error("Application smoke test failed", extra={"error_type": type(exc).__name__})
        return 1
    finally:
        await hud.quit()


def main() -> int:
    parser = argparse.ArgumentParser(description="Sasha desktop assistant")
    parser.add_argument("--demo", action="store_true", help="Use local sandbox fixtures and fake desktop actions")
    parser.add_argument("--smoke-test", action="store_true", help="Verify startup and exit")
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
        state_dir = settings.data_dir
        if args.demo and args.smoke_test:
            state_dir = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="SashaSmoke-")))
            settings = settings.model_copy(update={"workspace": state_dir})
        store = Store(state_dir / "sasha.sqlite3")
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
        with loop:
            if args.smoke_test:
                result = loop.create_task(smoke_test(hud, origin if packaged else None))
            loop.run_forever()
            if args.smoke_test:
                return result.result() if result.done() else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
