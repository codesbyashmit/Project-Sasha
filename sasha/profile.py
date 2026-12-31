import re
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field, field_validator

if TYPE_CHECKING:
    from .store import Store

PROFILE_KEY = "desktop_profile"
DEFAULT_MODEL = "gemini-live-duplex-1"
DEFAULT_VOICE = "Kore"
DEFAULT_WAKE_PHRASE = "Hey Sasha"


class Profile(BaseModel):
    workspace: Path
    display_name: str = Field("", max_length=60)
    live_model: str = Field(DEFAULT_MODEL, max_length=100, pattern=r"^gemini-[a-z0-9-]+$")
    voice: str = Field(DEFAULT_VOICE, min_length=1, max_length=50)
    wake_enabled: bool = False
    wake_phrase: str = Field(DEFAULT_WAKE_PHRASE, max_length=48)
    wake_voice: bool = False
    start_at_sign_in: bool = False

    @field_validator("wake_phrase")
    @classmethod
    def valid_phrase(cls, phrase: str) -> str:
        phrase = " ".join(phrase.split())
        if not re.fullmatch(r"[A-Za-z]+(?: [A-Za-z]+){1,4}", phrase):
            raise ValueError("Enter a wake phrase of two to five English words.")
        return phrase

    @classmethod
    def read(cls, store: "Store") -> "Profile | None":
        row = store.db.execute("SELECT value FROM settings WHERE key=?", (PROFILE_KEY,)).fetchone()
        return cls.model_validate_json(row["value"]) if row else None

    def save(self, store: "Store") -> None:
        store.db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (PROFILE_KEY, self.model_dump_json()))
