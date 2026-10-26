"""16 kHz mono capture. Audio stays in memory and the stream is closed at stop."""

from __future__ import annotations

from threading import Lock
from typing import TYPE_CHECKING

import numpy as np

from .controller import AudioSamples

if TYPE_CHECKING:
    import sounddevice as sd

SAMPLE_RATE = 16_000


class SoundDeviceAudioSource:
    """Bounded capture; overflow or truncation raises instead of typing partial text."""

    def __init__(self, *, device: int | str | None = None, max_seconds: float = 60) -> None:
        if not np.isfinite(max_seconds) or max_seconds < 1 / SAMPLE_RATE:
            raise ValueError("max_seconds must be finite and allow at least one sample")
        self._device = device
        self._max_samples = int(max_seconds * SAMPLE_RATE)
        self._stream: sd.InputStream | None = None
        self._chunks: list[AudioSamples] = []
        self._count = 0
        self._error: str | None = None
        self._lock = Lock()

    def _receive(
        self,
        indata: AudioSamples,
        frames: int,
        time_info: object,
        status: sd.CallbackFlags,
    ) -> None:
        with self._lock:
            if status:
                self._error = f"Audio capture failed: {status}"
            if self._count + frames > self._max_samples:
                self._error = "Utterance exceeded capture limit; stop and try a shorter utterance"
            if self._error is None:
                self._chunks.append(indata[:, 0].copy())
                self._count += frames

    def start(self) -> None:
        if self._stream is not None:
            return
        import sounddevice as sd

        with self._lock:
            self._chunks.clear()
            self._count = 0
            self._error = None
        stream = sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            device=self._device,
            callback=self._receive,
        )
        try:
            stream.start()
        except BaseException:
            try:
                stream.close()
            finally:
                with self._lock:
                    self._chunks.clear()
                    self._count = 0
                    self._error = None
            raise
        self._stream = stream

    def stop(self) -> AudioSamples:
        stream, self._stream = self._stream, None
        if stream is None:
            return np.empty(0, dtype=np.float32)
        try:
            try:
                stream.stop()
            finally:
                stream.close()
        finally:
            with self._lock:
                chunks, self._chunks = self._chunks, []
                error, self._error = self._error, None
                self._count = 0
        if error is not None:
            raise RuntimeError(error)
        return np.concatenate(chunks) if chunks else np.empty(0, dtype=np.float32)
