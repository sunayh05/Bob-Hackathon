"""16 kHz mono capture. Audio stays in memory and the stream is closed at stop."""

from __future__ import annotations

from collections.abc import Callable
from threading import Event, Lock, Thread
from typing import TYPE_CHECKING

import numpy as np

from .controller import AudioSamples

if TYPE_CHECKING:
    import sounddevice as sd

SAMPLE_RATE = 16_000


class SoundDeviceAudioSource:
    """Bounded capture; overflow or truncation raises instead of typing partial text."""

    def __init__(
        self,
        *,
        device: int | str | None = None,
        max_seconds: float = 60,
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        if not np.isfinite(max_seconds) or max_seconds < 1 / SAMPLE_RATE:
            raise ValueError("max_seconds must be finite and allow at least one sample")
        self._device = device
        self._max_samples = int(max_seconds * SAMPLE_RATE)
        self._stream: sd.InputStream | None = None
        self._chunks: list[AudioSamples] = []
        self._count = 0
        self._error: str | None = None
        self._lock = Lock()
        self._on_status = on_status
        self._monitor_stop = Event()
        self._monitor: Thread | None = None
        self._peak = 0.0

    def capture_status(self) -> str:
        with self._lock:
            count, peak, error = self._count, self._peak, self._error
        if error is not None:
            return f"Capture error: {error}. Stop recording and retry."
        if count == 0:
            return "Recording: no microphone samples arriving. Check permission/input device."
        return (
            f"Recording: {count / SAMPLE_RATE:.1f}s received; recent peak {peak:.4f}. "
            "Still waiting for stop: press V in the CAMERA window, or long-blink and reopen."
        )

    def _report_capture(self) -> None:
        while not self._monitor_stop.wait(2):
            if self._on_status is not None:
                self._on_status(self.capture_status())

    def _stop_monitor(self) -> None:
        self._monitor_stop.set()
        if self._monitor is not None:
            self._monitor.join()
            self._monitor = None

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
                self._peak = float(np.max(np.abs(indata))) if indata.size else 0.0

    def start(self) -> None:
        if self._stream is not None:
            return
        import sounddevice as sd

        with self._lock:
            self._chunks.clear()
            self._count = 0
            self._error = None
            self._peak = 0.0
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
        if self._on_status is not None:
            self._monitor_stop.clear()
            self._monitor = Thread(target=self._report_capture, name="voice-levels", daemon=True)
            self._monitor.start()

    def stop(self) -> AudioSamples:
        self._stop_monitor()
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

    def cancel(self) -> None:
        self._stop_monitor()
        stream, self._stream = self._stream, None
        if stream is None:
            return
        try:
            try:
                stream.stop()
            finally:
                stream.close()
        finally:
            with self._lock:
                self._chunks.clear()
                self._count = 0
                self._error = None
