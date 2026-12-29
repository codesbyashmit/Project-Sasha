import asyncio
import base64
import json
import time
from collections.abc import Callable
from contextlib import suppress

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from .audio import Audio
from .config import Settings
from .persona import instruction

URL = "wss://generativelanguage.googleapis.com/v1beta/interactions/live"
JOB_STATUS_TOOL = {
    "type": "function", "name": "job_status",
    "description": "Read a short local summary of actual job and reminder status.",
    "parameters": {"type": "object", "properties": {}},
}


def handshake(settings: Settings, preset: str, interaction_id: str | None = None) -> dict:
    if interaction_id:
        return {"event_type": "interaction.connect", "id": interaction_id}
    return {
        "event_type": "interaction.create", "model": settings.live_model, "store": False,
        "system_instruction": instruction(preset),
        "generation_config": {"thinking_level": "low",
                              "speech_config": [{"voice": settings.voice, "language": "en-US"}],
                              "audio_config": {"input_stream": "audio/pcm;rate=16000"}},
        "tools": [JOB_STATUS_TOOL],
    }


async def send(socket, event: dict) -> None:
    await socket.send(json.dumps(event))


class Voice:
    def __init__(self, settings: Settings, transcript: Callable[[str, str, bool], None],
                 status: Callable[[], str], changed: Callable[[str], None]):
        self.settings, self.transcript, self.status, self.changed = settings, transcript, status, changed
        self.audio = Audio()
        self.task: asyncio.Task | None = None
        self.socket = None
        self.ready = False
        self.push_held = False
        self.last_frame = 0.0
        self.finish = asyncio.Event()

    def start(self, preset: str) -> None:
        if self.task is None or self.task.done():
            if self.settings.gemini_key is None:
                raise ValueError("Set GEMINI_API_KEY to enable voice.")
            self.finish.clear()
            self.task = asyncio.create_task(self._run(preset))

    def listen(self, active: bool, *, push: bool = False) -> None:
        self.audio.record = active
        self.push_held = push
        if push:
            self.audio.playback.interrupt()
        else:
            self.audio.playback.interrupt(muted=False)

    def interrupt(self) -> None:
        self.audio.playback.interrupt()

    async def stop(self) -> None:
        self.audio.record = False
        self.interrupt()
        self.finish.set()
        if self.socket is not None:
            with suppress(OSError, TimeoutError, ConnectionClosed):
                async with asyncio.timeout(1):
                    await send(self.socket, {"event_type": "interaction.complete"})
        if self.task is not None:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None

    async def share(self, jpeg: bytes) -> None:
        if not self.ready or self.socket is None:
            raise ValueError("Start a live voice session before sharing a frame.")
        if len(jpeg) > 350_000 or time.monotonic() - self.last_frame < 1:
            raise ValueError("Wait a second before sharing another frame.")
        self.last_frame = time.monotonic()
        await send(self.socket, {"event_type": "input.video.append", "mime_type": "image/jpeg",
                                 "data": base64.b64encode(jpeg).decode("ascii")})

    async def _run(self, preset: str) -> None:
        interaction_id = None
        status_after = "Voice off"
        try:
            self.changed("Connecting voice")
            async with asyncio.timeout(600):
                with self.audio.input_stream(), self.audio.output_stream():
                    for attempt in range(4):
                        if self.finish.is_set():
                            break
                        try:
                            headers = {"x-goog-api-key": self.settings.gemini_key.get_secret_value()}
                            async with connect(URL, additional_headers=headers, open_timeout=10,
                                               close_timeout=1, max_size=512_000, max_queue=16) as socket:
                                self.socket = socket
                                await send(socket, handshake(self.settings, preset, interaction_id))
                                async with asyncio.timeout(10):
                                    response = json.loads(await socket.recv())
                                    while response.get("event_type") == "interaction.status_update":
                                        response = json.loads(await socket.recv())
                                if response.get("event_type") not in {"interaction.created", "interaction.connected"}:
                                    if interaction_id:
                                        interaction_id = None
                                        continue
                                    raise ValueError("Gemini rejected this model, voice, or account configuration.")
                                interaction_id = response.get("interaction_id", interaction_id)
                                self.ready = True
                                self.changed("Voice connected · mic gated")
                                if not await self._session(socket):
                                    break
                        except (OSError, TimeoutError, ConnectionClosed):
                            interaction_id = None
                        finally:
                            self.ready = False
                            self.socket = None
                            self.audio.playback.interrupt(muted=False)
                        if attempt == 3:
                            raise ValueError("Reconnection limit reached.")
                        self.changed("Reconnecting voice")
                        await asyncio.sleep(min(0.5 * (2 ** attempt), 3))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            status_after = str(exc) if isinstance(exc, ValueError) else f"Voice unavailable ({type(exc).__name__})"
        finally:
            self.audio.record = False
            self.audio.playback.interrupt()
            self.changed("Voice off")
            if status_after != "Voice off":
                self.changed(status_after)

    async def _pump(self, socket) -> None:
        while not self.finish.is_set():
            await send(socket, {"event_type": "input.audio.append",
                                "data": base64.b64encode(self.audio.frame()).decode("ascii")})
            await asyncio.sleep(0.1)

    async def _session(self, socket) -> bool:
        pump = asyncio.create_task(self._pump(socket))
        listen = asyncio.create_task(self._receive(socket))
        try:
            done, _ = await asyncio.wait({pump, listen}, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
            return listen.result() if listen in done else False
        finally:
            pump.cancel()
            listen.cancel()
            await asyncio.gather(pump, listen, return_exceptions=True)

    async def _receive(self, socket) -> bool:
        transcripts: dict[str, tuple[str, str]] = {}
        async for message in socket:
            event = json.loads(message)
            kind = event.get("event_type")
            transcript_id = event.get("transcript_id", "")
            if kind == "interaction.requires_reconnection":
                return True
            if kind == "interaction.completed":
                return False
            if kind == "error":
                raise ValueError("Gemini returned a live session error.")
            if kind == "output.audio.start":
                if not self.push_held:
                    self.audio.playback.interrupt(muted=False)
                self.changed("Speaking")
            if kind == "output.audio.append" and event.get("data"):
                self.audio.playback.append(base64.b64decode(event["data"], validate=True))
            if kind == "output.audio.stop":
                self.changed("Listening" if self.audio.record else "Voice connected · mic gated")
            if kind == "output.transcript.start":
                if len(transcripts) < 12:
                    source = event.get("source", "model")
                    transcripts[transcript_id] = (source, "")
                    if source == "user" and self.audio.record:
                        self.audio.playback.interrupt()
            if transcript_id in transcripts and kind == "output.transcript.delta":
                source, text = transcripts[transcript_id]
                delta = str(event.get("text", ""))[:2000]
                if event.get("transcription_type") == "interim":
                    self.transcript(source, (text + delta)[-2000:], False)
                else:
                    transcripts[transcript_id] = (source, (text + delta)[:2000])
            if transcript_id in transcripts and kind == "output.transcript.stop":
                source, text = transcripts.pop(transcript_id)
                if source == "user" and not self.push_held:
                    self.audio.playback.interrupt(muted=False)
                self.transcript(source, text, True)
            if kind == "function_call":
                allowed = event.get("name") == "job_status" and not event.get("arguments")
                await send(socket, {"event_type": "function_result", "call_id": event["call_id"],
                                    "name": event["name"], "is_error": not allowed,
                                    "result": {"status": self.status()} if allowed else {"error": "Unsupported tool"}})
        return not self.finish.is_set()

