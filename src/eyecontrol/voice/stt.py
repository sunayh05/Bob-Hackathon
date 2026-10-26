"""Offline CPU recognition; model installation is an explicit separate step."""

from __future__ import annotations

import numpy as np

from .controller import AudioSamples


class FasterWhisperTranscriber:
    def __init__(self, model: str = "tiny.en", *, cpu_threads: int = 4) -> None:
        from faster_whisper import WhisperModel

        self._model = WhisperModel(
            model,
            device="cpu",
            compute_type="int8",
            cpu_threads=cpu_threads,
            local_files_only=True,
        )

    def transcribe(self, samples: AudioSamples) -> str:
        if samples.ndim != 1 or not np.isfinite(samples).all():
            raise ValueError("Expected finite mono float32 samples at 16000 Hz")
        if samples.size == 0 or np.max(np.abs(samples)) < 0.001:
            return ""
        segments, _ = self._model.transcribe(
            samples,
            language="en",
            beam_size=1,
            vad_filter=True,
            condition_on_previous_text=False,
        )
        return "".join(segment.text for segment in segments).strip()
