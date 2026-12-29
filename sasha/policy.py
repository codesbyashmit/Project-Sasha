import re
from pathlib import Path

from .models import CollectArgs, MessageArgs, NoteArgs, OpenArgs, PageArgs

TOOLS = {
    "collect": CollectArgs,
    "collect_page": PageArgs,
    "notes": NoteArgs,
    "open_app": OpenArgs,
    "simulated_message": MessageArgs,
}


def validate(kind: str, payload: dict) -> dict:
    if kind not in TOOLS:
        raise ValueError("That tool is unavailable.")
    return TOOLS[kind].model_validate(payload).model_dump()


def scoped_path(root: Path, relative: str) -> Path:
    path = Path(relative)
    if not relative.strip() or path.anchor or ".." in path.parts:
        raise ValueError("Use a relative path inside the configured workspace.")
    for part in path.parts:
        if ":" in part or part.endswith((" ", ".")) or re.fullmatch(
            r"(?:CON|NUL|PRN|AUX|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?", part, re.I
        ):
            raise ValueError("Unsupported special filesystem path.")
    candidate = (root / path).resolve()
    if not candidate.is_relative_to(root.resolve()):
        raise ValueError("The requested path leaves the configured workspace.")
    if any(part.casefold() in {".git", ".upstream", ".venv", ".env"} or part.casefold().startswith(".env.")
           for part in candidate.relative_to(root.resolve()).parts):
        raise ValueError("That private workspace path is outside tool scope.")
    return candidate


def requires_approval(kind: str) -> bool:
    return kind == "simulated_message"

