import hashlib
import logging
import os
import sys
from pathlib import Path

logger = logging.getLogger(__name__)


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
            if exc.winerror != 1168:
                logger.warning("Windows Credential Manager read failed (%d)", exc.winerror)
            return None
        blob = item["CredentialBlob"]
        return blob.decode("utf-16-le") if isinstance(blob, bytes) else blob

    def write(self, secret: str) -> None:
        import pywintypes
        import win32cred

        try:
            win32cred.CredWrite({
                "Type": win32cred.CRED_TYPE_GENERIC,
                "TargetName": self.target,
                "UserName": "Gemini",
                "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
                "CredentialBlob": secret,
            }, 0)
        except pywintypes.error:
            raise OSError("Windows Credential Manager could not save the key.") from None

    def delete(self) -> None:
        import pywintypes
        import win32cred

        try:
            win32cred.CredDelete(self.target, win32cred.CRED_TYPE_GENERIC, 0)
        except pywintypes.error as exc:
            if exc.winerror != 1168:
                raise OSError("Windows Credential Manager could not remove the key.") from None
