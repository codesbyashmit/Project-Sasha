import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field, SecretStr


class Settings(BaseModel):
    workspace: Path
    data_dir: Path
    dive_exe: Path
    gemini_key: SecretStr | None = None
    live_model: str = Field("gemini-live-duplex-1", pattern=r"^gemini-[a-z0-9-]+$")
    voice: str = Field("Kore", min_length=1, max_length=50)

    @classmethod
    def load(cls) -> "Settings":
        load_dotenv(Path.cwd() / ".env")
        workspace = Path(os.environ.get("SASHA_WORKSPACE", str(Path.cwd()))).resolve()
        default_data_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Sasha"
        release = workspace / "wisperdive/target/release/wisperdive.exe"
        debug = workspace / "wisperdive/target/debug/wisperdive.exe"
        default_exe = release if release.is_file() or not debug.is_file() else debug
        return cls(
            workspace=workspace,
            data_dir=Path(os.environ.get("SASHA_DATA_DIR", str(default_data_dir))).resolve(),
            dive_exe=Path(os.environ.get("SASHA_DIVE_EXE", str(default_exe))).resolve(),
            gemini_key=os.environ.get("GEMINI_API_KEY") or None,
            live_model=os.environ.get("SASHA_LIVE_MODEL", "gemini-live-duplex-1"),
            voice=os.environ.get("SASHA_VOICE", "Kore"),
        )

