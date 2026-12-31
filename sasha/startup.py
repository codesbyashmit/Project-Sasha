import subprocess
import sys

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "ProjectSasha"
PACKAGE_MUTEX = r"Local\ProjectSasha.Package.Running"


def available() -> bool:
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def mark_installed_process():
    if available():
        import win32event

        return win32event.CreateMutex(None, False, PACKAGE_MUTEX)
    return None


def set_enabled(enabled: bool) -> None:
    if not available():
        if enabled:
            raise ValueError("Start at sign-in is available in the installed Windows app.")
        return

    import winreg

    if enabled:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            command = subprocess.list2cmdline([sys.executable, "--tray"])
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, command)
    else:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, RUN_VALUE)
        except FileNotFoundError:
            pass
