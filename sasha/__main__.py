import argparse
import asyncio
from contextlib import ExitStack
from pathlib import Path

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox
from qasync import QEventLoop

from .config import Settings
from .demo import demo_server
from .dive import DiveDriver, FakeDiveDriver
from .downloads import Downloads
from .local import LocalState
from .logs import configure
from .router import Router
from .store import Store
from .ui import Hud
from .windows import verify_window
from .work import Work


async def verify_fake(_app: str) -> bool:
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Sasha desktop assistant")
    parser.add_argument("--demo", action="store_true", help="Use local sandbox fixtures and fake desktop actions")
    parser.add_argument("--smoke-test", action="store_true", help="Launch the HUD and exit after one second")
    args = parser.parse_args()
    settings = Settings.load()
    if args.demo:
        demo = Path.cwd() / ".sasha-demo"
        settings = settings.model_copy(update={"workspace": demo, "data_dir": demo / "state"})
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    app.setApplicationName("Sasha")
    app.setQuitOnLastWindowClosed(False)
    lock = QLockFile(str(settings.data_dir / "sasha.lock"))
    if not lock.tryLock(0):
        QMessageBox.warning(None, "Sasha", "Sasha is already using this state directory.")
        return 1
    configure(settings.data_dir)
    loop = QEventLoop(app)
    asyncio.set_event_loop(loop)
    with ExitStack() as stack:
        store = Store(settings.data_dir / "sasha.sqlite3")
        stack.callback(store.close)
        origin, urls = stack.enter_context(demo_server(settings.workspace)) if args.demo else (None, [])
        # Recover immediately on startup. The instance lock proves the previous local worker is gone.
        store.db.execute("UPDATE jobs SET lease_until=0 WHERE state='running'")
        desktop = FakeDiveDriver() if args.demo else DiveDriver(settings.dive_exe)
        downloads = Downloads(store, settings.workspace, origin)
        work = Work(store, settings.workspace, desktop, downloads, verify_fake if args.demo else verify_window)
        router = Router(work, LocalState(store), urls)
        hud = Hud(app, settings, router, demo=args.demo)
        hud.show()
        if args.smoke_test:
            QTimer.singleShot(1000, lambda: asyncio.create_task(hud.quit()))
        with loop:
            loop.run_forever()
    lock.unlock()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

