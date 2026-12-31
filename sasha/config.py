import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field, SecretStr

from .profile import DEFAULT_MODEL, DEFAULT_VOICE, Profile


def bundle_dir() -> Path | None:
    root = getattr(sys, "_MEIPASS", None)
    return Path(root) if getattr(sys, "frozen", False) and root else None


class Settings(BaseModel):
    workspace: Path
    data_dir: Path
    dive_exe: Path
    wake_exe: Path | None = None
    gemini_key: SecretStr | None = None
    live_model: str = Field(DEFAULT_MODEL, pattern=r"^gemini-[a-z0-9-]+$")
    voice: str = Field(DEFAULT_VOICE, min_length=1, max_length=50)

    @classmethod
    def load(cls, profile: Profile | None = None, saved_key: str | None = None) -> "Settings":
        packaged = bundle_dir()
        if packaged is None:
            load_dotenv(Path.cwd() / ".env")
        default_workspace = Path.home() / "Sasha Workspace" if packaged else Path.cwd()
        configured_workspace = profile.workspace if profile else default_workspace
        workspace = Path(os.environ.get("SASHA_WORKSPACE", str(configured_workspace))).resolve()
        default_data_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Sasha"
        source_root = Path(__file__).resolve().parents[1]
        if packaged:
            default_exe = packaged / "engine/wisperdive.exe"
            wake_exe = packaged / "engine/SashaWake.exe"
        else:
            builds = [root / f"wisperdive/target/{kind}/wisperdive.exe"
                      for root in (workspace, source_root) for kind in ("release", "debug")]
            default_exe = next((path for path in builds if path.is_file()), builds[0])
            wake_exe = source_root / ".build/wake/SashaWake.exe"
        return cls(
            workspace=workspace,
            data_dir=Path(os.environ.get("SASHA_DATA_DIR", str(default_data_dir))).resolve(),
            dive_exe=Path(os.environ.get("SASHA_DIVE_EXE", str(default_exe))).resolve(),
            wake_exe=wake_exe,
            gemini_key=os.environ.get("GEMINI_API_KEY") or saved_key or None,
            live_model=os.environ.get("SASHA_LIVE_MODEL", profile.live_model if profile else DEFAULT_MODEL),
            voice=os.environ.get("SASHA_VOICE", profile.voice if profile else DEFAULT_VOICE),
        )
