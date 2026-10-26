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
    ) -> None:
        self._on_result = on_result
        self._audio = audio
        self._transcriber = transcriber
        self._typer = typer
        self._router = router if router is not None else IntentRouter()
        self._listening = False
        self._finalizing = False
        self._lock = RLock()

    def start(self) -> None:
        with self._lock:
            if self._finalizing:
                raise RuntimeError("Cannot start while an utterance is being finalized")
            if not self._listening:
                self._audio.start()
                self._listening = True

    def stop(self) -> None:
        with self._lock:
            if not self._listening:
                return
            self._listening = False
            self._finalizing = True
            try:
                samples = self._audio.stop()
                if samples.size == 0:
                    return
                text = self._transcriber.transcribe(samples).strip()
                if not text:
                    return
                kind = self._router.classify(text)
                if kind == "dictation" and self._typer is not None:
                    self._typer.type_text(text)
                self._on_result(text, kind)
            finally:
                self._finalizing = False
