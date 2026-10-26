"""Push-to-talk lifecycle with replaceable capture, recognition and typing."""

from __future__ import annotations

from collections.abc import Callable
from threading import RLock
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from .router import IntentRouter, ResultKind

AudioSamples = NDArray[np.float32]
ResultListener = Callable[[str, ResultKind], None]


class VoiceController(Protocol):
    def start(self) -> None: ...

    def stop(self) -> None: ...


class AudioSource(Protocol):
    def start(self) -> None: ...

    def stop(self) -> AudioSamples: ...

    def cancel(self) -> None: ...


class Transcriber(Protocol):
    def transcribe(self, samples: AudioSamples) -> str: ...


class TextSink(Protocol):
    def type_text(self, text: str) -> None: ...


class PushToTalkVoiceController:
    """Synchronous finalization; call stop on a worker if the UI must not block.

    Repeated start/stop calls are idempotent. A result is emitted once per nonempty
    transcript. Exceptions propagate to the caller, including capture and typing
    failures; no successful-looking result is emitted after a typing failure.
    """

    def __init__(
        self,
        on_result: ResultListener,
        *,
        audio: AudioSource,
        transcriber: Transcriber,
        typer: TextSink | None = None,
        router: IntentRouter | None = None,
        on_status: Callable[[str], None] | None = None,
        on_transcript: ResultListener | None = None,
    ) -> None:
        self._on_result = on_result
        self._audio = audio
        self._transcriber = transcriber
        self._typer = typer
        self._router = router if router is not None else IntentRouter()
        self._on_status = on_status
        self._on_transcript = on_transcript
        self._listening = False
        self._finalizing = False
        self._lock = RLock()

    def _status(self, message: str) -> None:
        if self._on_status is not None:
            self._on_status(message)

    def start(self) -> None:
        with self._lock:
            if self._finalizing:
                raise RuntimeError("Cannot start while an utterance is being finalized")
            if not self._listening:
                self._audio.start()
                self._listening = True
                self._status("Microphone recording. Speak now; stop listening to transcribe.")

    def stop(self) -> None:
        with self._lock:
            if not self._listening:
                return
            self._listening = False
            self._finalizing = True
            try:
                self._status("Stop received. Closing microphone capture...")
                samples = self._audio.stop()
                if samples.size == 0:
                    self._status("No audio captured. Check microphone permission and input device.")
                    return
                duration = samples.size / 16_000
                peak = float(np.max(np.abs(samples)))
                rms = float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))
                self._status(f"Captured {duration:.2f}s; peak {peak:.4f}, RMS {rms:.4f}.")
                if duration < 1:
                    self._status(
                        "Short recording: start listening, speak the full sentence, then stop."
                    )
                if peak < 0.001:
                    self._status(
                        "Input below recognition threshold. Check microphone selection and level."
                    )
                self._status("Recording stopped. Transcribing locally...")
                text = self._transcriber.transcribe(samples).strip()
                if not text:
                    self._status(
                        "No speech recognized. Check microphone input level, then try again."
                    )
                    return
                kind = self._router.classify(text)
                self._status(f"Recognized {kind}.")
                if self._on_transcript is not None:
                    self._on_transcript(text, kind)
                if kind == "dictation" and self._typer is not None:
                    self._status("Dictation: typing into the focused application...")
                    self._typer.type_text(text)
                    self._status("Dictation typing finished.")
                self._on_result(text, kind)
            finally:
                self._finalizing = False

    def cancel(self) -> None:
        with self._lock:
            if not self._listening:
                return
            self._listening = False
            self._finalizing = True
            try:
                self._audio.cancel()
                self._status("Recording cancelled; captured audio discarded.")
            finally:
                self._finalizing = False
