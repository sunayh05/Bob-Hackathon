"""Explicit synthetic-speech benchmark; never accesses the microphone or display."""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import time
import wave
from pathlib import Path

import numpy as np

from eyecontrol.voice import FasterWhisperTranscriber


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--synthetic",
        action="store_true",
        required=True,
        help="consent to temporary synthetic audio files from macOS say (deleted on exit)",
    )
    parser.add_argument("--model", default="tiny.en", help="already cached model or local path")
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    phrase = "Hello Bob, please add unit tests for this file."
    with tempfile.TemporaryDirectory(prefix="voice-benchmark-") as directory:
        aiff = Path(directory) / "synthetic.aiff"
        wav = Path(directory) / "synthetic.wav"
        subprocess.run(["/usr/bin/say", "-o", str(aiff), phrase], check=True)
        subprocess.run(
            [
                "/usr/bin/afconvert",
                "-f",
                "WAVE",
                "-d",
                "LEI16@16000",
                "-c",
                "1",
                str(aiff),
                str(wav),
            ],
            check=True,
        )
        with wave.open(str(wav), "rb") as recording:
            if (
                recording.getframerate() != 16000
                or recording.getnchannels() != 1
                or recording.getsampwidth() != 2
            ):
                raise RuntimeError("afconvert did not produce 16kHz mono PCM16")
            samples = np.frombuffer(
                recording.readframes(recording.getnframes()), dtype="<i2"
            ).astype(np.float32) / np.float32(32768)
    start = time.perf_counter()
    transcriber = FasterWhisperTranscriber(args.model)
    load_seconds = time.perf_counter() - start
    results = []
    for _ in range(args.runs):
        start = time.perf_counter()
        text = transcriber.transcribe(samples)
        results.append({"seconds": time.perf_counter() - start, "text": text})
    print(
        json.dumps(
            {
                "phrase": phrase,
                "audio_seconds": samples.size / 16000,
                "model": args.model,
                "load_seconds": load_seconds,
                "runs": results,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
