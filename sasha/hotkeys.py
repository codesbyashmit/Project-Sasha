import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QTimer


class Hotkeys(QAbstractNativeEventFilter):
    def __init__(self, app, pressed, released, stop):
        super().__init__()
        self.app = app
        self.pressed, self.released, self.stop = pressed, released, stop
        self.ids: set[int] = set()
        self.poll = QTimer()
        self.poll.setInterval(60)
        self.poll.timeout.connect(self._released)
        if sys.platform == "win32":
            for identifier, key in ((1, 0x78), (2, 0x7B)):
                if ctypes.windll.user32.RegisterHotKey(None, identifier, 0x4003, key):
                    self.ids.add(identifier)
            app.installNativeEventFilter(self)

    def nativeEventFilter(self, _event_type, message):
        event = wintypes.MSG.from_address(int(message))
        if event.message == 0x0312:
            if event.wParam == 1:
                self.pressed()
                self.poll.start()
                return True, 0
            if event.wParam == 2:
                self.stop()
                return True, 0
        return False, 0

    def _released(self):
        if not ctypes.windll.user32.GetAsyncKeyState(0x78) & 0x8000:
            self.poll.stop()
            self.released()

    def close(self):
        self.poll.stop()
        if sys.platform == "win32":
            for identifier in self.ids:
                ctypes.windll.user32.UnregisterHotKey(None, identifier)
            self.app.removeNativeEventFilter(self)

