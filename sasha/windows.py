import asyncio
import ctypes
import sys
from ctypes import wintypes


def _has_visible_window(app: str) -> bool:
    import win32gui
    import win32process
    import win32api

    executable = {"Calculator": {"calculatorapp.exe", "calculator.exe", "calc.exe"},
                  "Notepad": {"notepad.exe"}}[app]
    matches: list[bool] = []

    def process_matches(handle):
        _, pid = win32process.GetWindowThreadProcessId(handle)
        try:
            process = win32api.OpenProcess(0x1000, False, pid)
            try:
                path = ctypes.create_unicode_buffer(32768)
                size = wintypes.DWORD(len(path))
                query = ctypes.windll.kernel32.QueryFullProcessImageNameW
                query.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
                return bool(query(int(process), 0, path, ctypes.byref(size))) and (
                    path.value.rsplit("\\", 1)[-1].casefold() in executable
                )
            finally:
                process.Close()
        except (OSError, win32api.error):
            return False

    def visit(handle, _):
        if not win32gui.IsWindowVisible(handle):
            return
        if process_matches(handle):
            matches.append(True)
        elif win32gui.GetClassName(handle) == "ApplicationFrameWindow":
            win32gui.EnumChildWindows(handle, lambda child, _: matches.append(process_matches(child)), None)

    win32gui.EnumWindows(visit, None)
    return any(matches)


async def verify_window(app: str) -> bool:
    if sys.platform != "win32":
        return False
    for _ in range(20):
        if await asyncio.to_thread(_has_visible_window, app):
            return True
        await asyncio.sleep(0.2)
    return False

