from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt
from PySide6.QtGui import QScreen


def monitor_frame(screen: QScreen) -> bytes:
    image = screen.grabWindow(0)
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

