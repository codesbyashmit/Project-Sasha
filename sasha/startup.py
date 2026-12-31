import subprocess
import sys

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "ProjectSasha"


def available() -> bool:
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def set_enabled(enabled: bool) -> None:
    if not available():
        if enabled:
            raise ValueError("Start at sign-in is available in the installed Windows app.")
        return

    import winreg

    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            command = subprocess.list2cmdline([sys.executable, "--tray"])
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, RUN_VALUE)
            except FileNotFoundError:
                pass
