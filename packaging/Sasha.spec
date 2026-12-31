import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

root = Path(SPECPATH).parent
build = root / ".build"
assets = root / "wisperdive" / "assets"
datas = collect_data_files("sasha", includes=["schema.sql"])
datas += collect_data_files("playwright", includes=["driver/**"])
datas += [
    (str(Path(os.environ["SASHA_PACKAGE_DIVE"])), "engine"),
    (str(build / "wake/SashaWake.exe"), "engine"),
    (str(root / "wisperdive/LICENSE"), "engine"),
    (str(assets / "fonts/Inter-LICENSE.txt"), "engine"),
    (str(build / "branding/sasha.png"), "branding"),
    (str(assets / "fonts/Inter-Regular.ttf"), "branding"),
    (str(assets / "fonts/Inter-SemiBold.ttf"), "branding"),
]
for directory in (build / "browser").iterdir():
    if directory.is_dir() and directory.name.startswith(("chromium_headless_shell-", "ffmpeg-", "winldd-")):
        datas.append((str(directory), f"browser/{directory.name}"))

app = Analysis(
    [str(root / "packaging/entrypoint.py")],
    pathex=[str(root)],
    datas=datas,
    hiddenimports=["win32timezone"],
)
modules = PYZ(app.pure)
launcher = EXE(
    modules, app.scripts, [], exclude_binaries=True, name="Sasha",
    icon=str(build / "branding/sasha.ico"), console=False, upx=False,
)
bundle = COLLECT(launcher, app.binaries, app.datas, name="Sasha", upx=False)
