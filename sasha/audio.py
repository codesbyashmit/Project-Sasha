import queue
import threading

import sounddevice as sd

MIC_CHUNK = 3200
PLAYBACK_LIMIT = 48_000


class Playback:
    def __init__(self):
        self.lock = threading.Lock()
        self.data = bytearray()
        self.muted = False

    def append(self, pcm: bytes) -> None:
        with self.lock:
            if not self.muted and len(pcm) <= PLAYBACK_LIMIT:
                self.data.extend(pcm)
                if len(self.data) > PLAYBACK_LIMIT:
                    del self.data[:len(self.data) - PLAYBACK_LIMIT]

    def take(self, count: int) -> bytes:
        with self.lock:
            chunk = bytes(self.data[:count])
            del self.data[:count]
        return chunk.ljust(count, b"\0")

    def interrupt(self, *, muted: bool = True) -> None:
        with self.lock:
            self.data.clear()
            self.muted = muted


class Audio:
    def __init__(self):
        self.record = False
        self.failed = False
        self.frames: queue.Queue[bytes] = queue.Queue(maxsize=4)
        self.playback = Playback()

    def _capture(self, data, _frames, _time, status):
        if status.input_overflow:
            self.failed = True
        if self.record:
            try:
                self.frames.put_nowait(bytes(data))
            except queue.Full:
                pass

    def _play(self, data, _frames, _time, _status):
        data[:] = self.playback.take(len(data))

    def input_stream(self):
        return sd.RawInputStream(samplerate=16_000, channels=1, dtype="int16",
                                 blocksize=MIC_CHUNK // 2, callback=self._capture)

    def output_stream(self):
        return sd.RawOutputStream(samplerate=24_000, channels=1, dtype="int16", callback=self._play)

    def frame(self) -> bytes:
        if not self.record:
            while not self.frames.empty():
                try:
                    self.frames.get_nowait()
                except queue.Empty:
                    break
        try:
            return self.frames.get_nowait()
        except queue.Empty:
            return bytes(MIC_CHUNK)

