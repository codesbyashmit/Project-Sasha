import sys
from dataclasses import dataclass

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt
from PySide6.QtGui import QPixmap, QScreen


@dataclass(frozen=True)
class WindowTarget:
    title: str
    hwnd: int
    pid: int


def windows_for_capture() -> list[WindowTarget]:
    if sys.platform != "win32":
        return []
    import win32gui
    import win32process

    windows = []

    def visit(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
            return
        title = win32gui.GetWindowText(hwnd).strip()
        if not title or title == "Sasha" or any(
            token in title.casefold() for token in ("password", "credential", "security prompt")
        ):
            return
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        windows.append(WindowTarget(title, hwnd, pid))

    win32gui.EnumWindows(visit, None)
    return windows[:40]


def window_frame(screen: QScreen, target: WindowTarget) -> bytes:
    if target not in windows_for_capture():
        raise ValueError("The selected window changed. Select it again.")
    return encode_frame(screen.grabWindow(target.hwnd))


def monitor_frame(screen: QScreen) -> bytes:
    return encode_frame(screen.grabWindow(0))


def encode_frame(image: QPixmap) -> bytes:
    if image.isNull():
        raise ValueError("The selected display could not be captured.")
    if max(image.width(), image.height()) > 1280:
        image = image.scaled(1280, 1280, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    encoded = QByteArray()
    with QBuffer(encoded) as buffer:
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not image.save(buffer, "JPEG", 78):
            raise ValueError("The screen frame could not be encoded.")
    return bytes(encoded)

