import hashlib
import os
import sys
from pathlib import Path


class Credentials:
    """Save the Gemini key in the current user's Windows Credential Manager."""

    def __init__(self, data_dir: Path):
        scope = os.path.normcase(str(data_dir.resolve()))
        identifier = hashlib.sha256(scope.encode()).hexdigest()[:24]
        self.target = f"ProjectSasha/Gemini/{identifier}"

    def read(self) -> str | None:
        if sys.platform != "win32":
            return None
        import pywintypes
        import win32cred

        try:
            item = win32cred.CredRead(self.target, win32cred.CRED_TYPE_GENERIC, 0)
        except pywintypes.error as exc:
            if exc.winerror == 1168:
                return None
            raise
        return item["CredentialBlob"].decode("utf-8")

    def write(self, secret: str) -> None:
        import win32cred

        win32cred.CredWrite({
            "Type": win32cred.CRED_TYPE_GENERIC,
            "TargetName": self.target,
            "UserName": "Gemini",
            "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
            "CredentialBlob": secret.encode("utf-8"),
        }, 0)

    def delete(self) -> None:
        import pywintypes
        import win32cred

        try:
            win32cred.CredDelete(self.target, win32cred.CRED_TYPE_GENERIC, 0)
        except pywintypes.error as exc:
            if exc.winerror != 1168:
                raise
