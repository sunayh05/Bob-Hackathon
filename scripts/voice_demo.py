"""Space toggles push-to-talk; Ctrl+C quits. Dry-run needs no hardware or model."""

from __future__ import annotations

import argparse
import sys
import termios
import time
import tty
from math import isfinite

from eyecontrol.voice import (
    FasterWhisperTranscriber,
    IntentRouter,
    PushToTalkVoiceController,
    ResultKind,
    SoundDeviceAudioSource,
    TextTyper,
)
from eyecontrol.voice.controller import TextSink
from eyecontrol.voice.typing import AppKitClipboard, ClipboardTextTyper, paste_shortcut


class FocusDelayTyper:
    def __init__(self, typer: TextSink, delay: float) -> None:
        self._typer = typer
        self._delay = delay

    def type_text(self, text: str) -> None:
        print(f"\r\nFocus the target field now; typing in {self._delay:g}s.", flush=True)
        time.sleep(self._delay)
        self._typer.type_text(text)


def report(text: str, kind: ResultKind) -> None:
    print(f"\r\n{kind}: {text}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run", action="store_true", help="route typed text; no mic/model/typing"
    )
    parser.add_argument("--text", help="one dry-run transcript instead of interactive input")
    parser.add_argument("--type", action="store_true", help="opt in to dictation input injection")
    parser.add_argument("--backend", choices=("quartz", "clipboard"), default="quartz")
    parser.add_argument(
        "--focus-delay", type=float, default=3, help="seconds to refocus before typing"
    )
    parser.add_argument(
        "--model", default="tiny.en", help="cached faster-whisper name or model path"
    )
    parser.add_argument(
        "--wake-word", action="append", help="replace default wake words (repeatable)"
    )
    parser.add_argument("--device", help="sounddevice input device name")
    parser.add_argument("--download-model", action="store_true", help="download model and exit")
    args = parser.parse_args()
    if not isfinite(args.focus_delay) or args.focus_delay < 0:
        parser.error("--focus-delay must be finite and nonnegative")
    if args.text is not None and not args.dry_run:
        parser.error("--text requires --dry-run")
    if args.download_model:
        if args.dry_run:
            parser.error("--download-model cannot be combined with --dry-run")
        from faster_whisper.utils import download_model

        print(download_model(args.model))
        return
    router = IntentRouter(wake_words=tuple(args.wake_word or ("bob", "command")))
    if args.dry_run:
        if args.type:
            print("DRY RUN: input injection disabled.")
        if args.text is not None:
            report(args.text, router.classify(args.text))
            return
        print("DRY RUN: enter transcripts; Ctrl+D or Ctrl+C exits. No microphone or model.")
        while True:
            try:
                text = input("> ")
            except EOFError:
                return
            report(text, router.classify(text))
    if not sys.stdin.isatty():
        parser.error("Live mode needs an interactive terminal")
    typer: TextSink | None = None
    if args.type:
        backend: TextSink = (
            ClipboardTextTyper(AppKitClipboard(), paste_shortcut)
            if args.backend == "clipboard"
            else TextTyper()
        )
        typer = FocusDelayTyper(backend, args.focus_delay)
    controller = PushToTalkVoiceController(
        report,
        audio=SoundDeviceAudioSource(device=args.device),
        transcriber=FasterWhisperTranscriber(args.model),
        typer=typer,
        router=router,
    )
    print("Space: start/stop (toggle, not key-up). Ctrl+C: finalize and quit.", flush=True)
    settings = termios.tcgetattr(sys.stdin)
    listening = False
    try:
        tty.setcbreak(sys.stdin.fileno())
        while True:
            key = sys.stdin.read(1)
            if not key:
                break
            if key == " ":
                if listening:
                    controller.stop()
                else:
                    controller.start()
                listening = not listening
                print("\r\nListening..." if listening else "\r\nStopped.", flush=True)
    finally:
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, settings)
        controller.stop()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
