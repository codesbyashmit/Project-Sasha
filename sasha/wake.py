import asyncio
import subprocess
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
WINDOWS_ERRORS = {
    "speech-language": "Install an English Windows speech recognition language to use the wake word.",
    "microphone": "Windows could not open the microphone for wake detection.",
    "recognition": "Windows speech recognition did not start.",
}


class WakeError(RuntimeError):
    pass


async def listen_once(executable: Path | None, phrase: str, started: Callable[[], None]) -> None:
    if executable is None or not executable.is_file():
        raise WakeError("Local wake detection is unavailable in this build.")
    child = await asyncio.create_subprocess_exec(
        str(executable), "--listen", phrase,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, creationflags=NO_WINDOW,
    )
    try:
        async with asyncio.timeout(12):
            line = await child.stdout.readline()
            if not line.startswith(b"READY"):
                raise _wake_error(line)
        started()
        line = await child.stdout.readline()
        if line.strip() != b"DETECTED":
            raise _wake_error(line)
    except TimeoutError:
        raise WakeError("Windows speech recognition timed out.") from None
    finally:
        if child.stdin is not None:
            child.stdin.close()
        if child.returncode is None:
            try:
                async with asyncio.timeout(2):
                    await child.wait()
            except TimeoutError:
                with suppress(ProcessLookupError):
                    child.kill()
                await child.wait()


def _wake_error(line: bytes) -> WakeError:
    code = line.removeprefix(b"ERROR ").decode("ascii", errors="ignore").strip()
    return WakeError(WINDOWS_ERRORS.get(code, "Local wake detection stopped unexpectedly."))


class WakeController:
    def __init__(self, executable: Path | None, phrase: str, status: Callable[[str], None],
                 detected: Callable[[], None]):
        self.executable, self.phrase = executable, phrase
        self.status, self.detected = status, detected
        self.task: asyncio.Task | None = None
        self.failed = False

    def start(self) -> None:
        if not self.failed and (self.task is None or self.task.done()):
            self.task = asyncio.create_task(self._listen())

    async def _listen(self) -> None:
        try:
            await listen_once(self.executable, self.phrase, lambda: self.status(f'Listening locally for “{self.phrase}”'))
        except (WakeError, OSError) as exc:
            self.failed = True
            self.status(str(exc) if isinstance(exc, WakeError) else "Local wake detection could not start.")
        else:
            self.detected()

    async def stop(self) -> None:
        task, self.task = self.task, None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
