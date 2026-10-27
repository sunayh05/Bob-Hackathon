"""Approval-gated Bob Shell execution for voice commands."""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections.abc import Callable
from math import isfinite
from pathlib import Path
from threading import Lock, Thread
from time import monotonic

from eyecontrol.daemon.activity import TaskActivity

from .controller import AudioSource, PushToTalkVoiceController, TextSink, Transcriber
from .router import ResultKind, local_tracking_command

MAX_SPEECH_CHARACTERS = 400
MAX_SPEECH_WORDS = 60
SPEECH_RATE = 200
SPEECH_TIMEOUT_SECONDS = 30
BOB_TIMEOUT_SECONDS = 120
APPROVAL_TIMEOUT_SECONDS = 60


class BobCommandError(RuntimeError):
    """Bob Shell could not complete the requested action."""


class SpeechPlaybackError(BobCommandError):
    """Local speech failed, independently of Bob's execution result."""


def _result_summary(output: str, activity: TaskActivity | None = None) -> str:
    events: list[dict[str, object]] = []
    for line in output.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as error:
            raise BobCommandError("Bob Shell returned invalid JSON output.") from error
        if not isinstance(event, dict):
            raise BobCommandError("Bob Shell returned an invalid result object.")
        events.append(event)
    errors = [
        str(event.get("message", "Unspecified CLI error"))
        for event in events
        if event.get("type") == "error"
    ]
    if errors:
        raise BobCommandError("; ".join(errors))
    results = [event for event in events if event.get("type") == "result"]
    if len(results) != 1 or results[0].get("status") != "success":
        raise BobCommandError("Bob Shell returned no successful task result.")
    result = results[0]
    summary = result.get("last_message")
    if not isinstance(summary, str) or not summary.strip():
        raise BobCommandError("Bob Shell returned no result summary.")
    stats = result.get("stats")
    if isinstance(stats, dict):
        count = stats.get("tool_calls")
        if isinstance(count, int) and not isinstance(count, bool):
            print(f"Voice: Bob reported {count} tool calls (not proof of file edits).", flush=True)
            if activity is not None:
                activity.update(tool_calls=count)
    print(f"Bob result:\n{summary.strip()}", flush=True)
    return summary.strip()


def say(text: str) -> None:
    """Speak a bounded message using the same macOS `say` path as the MCP tool."""
    spoken = " ".join(text[:MAX_SPEECH_CHARACTERS].split()[:MAX_SPEECH_WORDS])
    if not spoken:
        raise ValueError("spoken text cannot be empty")
    try:
        subprocess.run(
            ["say", "-r", str(SPEECH_RATE), spoken],
            check=True,
            capture_output=True,
            text=True,
            timeout=SPEECH_TIMEOUT_SECONDS,
            shell=False,
        )
    except FileNotFoundError as error:
        raise SpeechPlaybackError("The macOS `say` command was not found.") from error
    except subprocess.TimeoutExpired as error:
        raise SpeechPlaybackError("macOS speech playback timed out.") from error
    except subprocess.CalledProcessError as error:
        detail = error.stderr.strip() if isinstance(error.stderr, str) else ""
        raise SpeechPlaybackError(detail or "macOS speech playback failed.") from error


class BobCommandRunner:
    """Run one approved voice command from the trusted repository directory."""

    def __init__(
        self,
        repository: Path,
        *,
        timeout: float = BOB_TIMEOUT_SECONDS,
        executable: str = "bob",
        speak: Callable[[str], None] = say,
        activity: TaskActivity | None = None,
    ) -> None:
        if not repository.is_dir():
            raise ValueError(f"repository is not a directory: {repository}")
        if not isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        self.repository = repository.resolve()
        self.timeout = timeout
        self.executable = executable
        self._speak = speak
        self._activity = activity

    def _demo_files(self) -> dict[str, str]:
        demo = self.repository / "demo"
        if not demo.is_dir() or demo.is_symlink():
            return {}
        files: dict[str, str] = {}
        for path in demo.rglob("*"):
            relative = path.relative_to(self.repository)
            if any(part.startswith(".") or part == "__pycache__" for part in relative.parts):
                continue
            if (
                path.is_file()
                and not path.is_symlink()
                and path.resolve().is_relative_to(demo.resolve())
            ):
                files[str(relative)] = hashlib.sha256(path.read_bytes()).hexdigest()
        return files

    def run(self, text: str, *, approved: bool = False) -> str:
        if not approved:
            raise BobCommandError("Bob command requires a deliberate-blink approval.")
        prompt = text.strip()
        if not prompt:
            raise ValueError("Bob prompt cannot be empty")
        if prompt.startswith("-"):
            raise BobCommandError("Bob prompts cannot begin with an option-like flag.")
        arguments = [
            self.executable,
            "run",
            "--workspace",
            str(self.repository),
            "--mode",
            "hands-free",
            "--format",
            "json",
        ]
        arguments += ["--", prompt]
        before = self._demo_files() if self._activity is not None else {}
        if self._activity is not None:
            self._activity.update(
                stage="running",
                message="Bob Shell is working.",
                result="",
                changed_files=[],
                tool_calls=None,
            )
        try:
            result = subprocess.run(
                arguments,
                cwd=self.repository,
                check=True,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                shell=False,
            )
        except FileNotFoundError as error:
            raise BobCommandError("Bob Shell executable `bob` was not found on PATH.") from error
        except subprocess.TimeoutExpired as error:
            raise BobCommandError(f"Bob Shell timed out after {self.timeout:g} seconds.") from error
        except subprocess.CalledProcessError as error:
            detail = error.stderr.strip() if isinstance(error.stderr, str) else ""
            if isinstance(error.stdout, str) and error.stdout.strip():
                print(f"Bob CLI output:\n{error.stdout.strip()}", flush=True)
            message = detail or f"Bob Shell exited with status {error.returncode}."
            raise BobCommandError(message) from error

        if result.stderr.strip():
            print(f"Bob CLI diagnostics:\n{result.stderr.strip()}", flush=True)
        summary = _result_summary(result.stdout, self._activity)
        if self._activity is not None:
            after = self._demo_files()
            changed = sorted(
                name for name in before.keys() | after.keys() if before.get(name) != after.get(name)
            )
            self._activity.update(
                stage="speaking",
                message="Bob returned a result. Verify the edits and tests.",
                result=summary[:20000],
                changed_files=changed,
            )
        try:
            self._speak(summary)
        except SpeechPlaybackError as error:
            print(
                f"Voice: Bob Shell exited successfully, but speech playback failed: {error} "
                "Check the file changes before retrying the task.",
                flush=True,
            )
            if self._activity is not None:
                self._activity.update(message=f"Bob returned; narration failed: {error}")
        if self._activity is not None:
            self._activity.update(stage="result")
        return summary


class BobApproval:
    """Hold a recognized command until a deliberate blink or its expiry."""

    def __init__(
        self,
        runner: BobCommandRunner,
        *,
        speak: Callable[[str], None] = say,
        clock: Callable[[], float] = monotonic,
        activity: TaskActivity | None = None,
    ) -> None:
        self._runner = runner
        self._speak = speak
        self._clock = clock
        self._lock = Lock()
        self._pending: tuple[str, float] | None = None
        self._generation = 0
        self._activity = activity

    def request(self, text: str) -> None:
        with self._lock:
            self._generation += 1
            generation = self._generation
            replaced = self._pending is not None
            self._pending = None
        if self._activity is not None:
            self._activity.update(
                stage="prompting",
                transcript=text,
                result="",
                changed_files=[],
                message="Preparing approval. Wait for the approval banner before blinking.",
            )
        if replaced:
            self._speak("The previous Bob request was cancelled.")
        self._speak("Bob heard your command. Deliberately blink within 60 seconds to approve.")
        with self._lock:
            if generation == self._generation:
                self._pending = (text, self._clock() + APPROVAL_TIMEOUT_SECONDS)
                if self._activity is not None:
                    self._activity.update(
                        stage="approval",
                        message="Blink deliberately to approve, or pause to cancel.",
                    )
                print(
                    "Voice: Awaiting approval. Close both eyes for 0.45 to under 3 seconds "
                    "and reopen. This approves Bob, not listening. Hold 3 seconds to cancel.",
                    flush=True,
                )

    def cancel_pending(self) -> None:
        with self._lock:
            self._generation += 1
            self._pending = None
            if self._activity is not None and self._activity.snapshot()["stage"] in (
                "approval",
                "prompting",
                "queued",
            ):
                self._activity.update(stage="cancelled", message="Pending request cancelled.")

    def has_pending_command(self) -> bool:
        with self._lock:
            return self._pending is not None

    def confirm(self) -> bool:
        with self._lock:
            pending, self._pending = self._pending, None
        if pending is None:
            return False
        text, expires = pending
        if self._clock() >= expires:
            if self._activity is not None:
                self._activity.update(stage="cancelled", message="Approval expired; task not run.")
            self._speak("Approval expired. The Bob command was cancelled.")
            return True
        print("Voice: Approval received. Running Bob...", flush=True)
        try:
            self._runner.run(text, approved=True)
        except BobCommandError as error:
            if self._activity is not None:
                self._activity.update(stage="error", message=f"Bob failed: {error}")
            print(f"Voice: Bob failed: {error}", flush=True)
            self._speak(f"Bob could not complete the command: {error}")
        else:
            print("Voice: Bob returned a result. Verify any requested file changes.", flush=True)
        return True


class BobVoiceController:
    """Adapt voice capture and transcription to the daemon's worker-thread hooks."""

    def __init__(
        self,
        *,
        audio: AudioSource,
        transcriber: Transcriber,
        typer: TextSink,
        runner: BobCommandRunner,
        speak: Callable[[str], None] = say,
        debug_transcripts: bool = False,
        activity: TaskActivity | None = None,
        on_tracking_command: Callable[[str], None] | None = None,
        auto_approve: bool = True,
        background_tasks: bool = False,
    ) -> None:
        self._approval = BobApproval(runner, speak=speak, activity=activity)
        self._runner = runner
        self._auto_approve = auto_approve
        self._speak = speak
        self._background_tasks = background_tasks
        self._task: Thread | None = None
        self._on_tracking_command = on_tracking_command
        self._activity = activity
        self._typer = typer
        self._debug_transcripts = debug_transcripts
        self._controller = PushToTalkVoiceController(
            self._on_result,
            audio=audio,
            transcriber=transcriber,
            typer=typer,
            on_status=self._on_status,
            on_transcript=self._on_transcript,
        )

    def _on_status(self, message: str) -> None:
        print(f"Voice: {message}", flush=True)
        if self._activity is not None:
            self._activity.update(message=message)

    def _on_transcript(self, text: str, kind: ResultKind) -> None:
        if self._activity is not None:
            self._activity.update(transcript=text, message=f"Recognized {kind}.")
        if self._debug_transcripts:
            print(f"Voice transcript ({kind}): {text!r}", flush=True)

    def _on_result(self, text: str, kind: ResultKind) -> None:
        local = local_tracking_command(text)
        if local is not None:
            if self._on_tracking_command is None:
                raise ValueError("local tracking control is not connected")
            self._on_tracking_command(local)
            print(f"Voice: {local.capitalize()} (local; Bob not called).", flush=True)
            if self._activity is not None:
                self._activity.update(stage="ready", message=f"{local.capitalize()} (local)")
            return
        if kind == "command":
            self.request_command(text)
        else:
            print(
                "Voice: Dictation is not a Bob task. Begin a coding request with "
                "'Bob,' or 'Command'.",
                flush=True,
            )

    def start(self) -> None:
        if self._activity is not None:
            self._activity.update(stage="recording", message="Recording. Speak, then stop.")
        self._controller.start()

    def stop(self) -> None:
        if self._activity is not None:
            self._activity.update(stage="transcribing", message="Transcribing locally.")
        self._controller.stop()
        if self._activity is not None and self._activity.snapshot()["stage"] == "transcribing":
            self._activity.update(stage="ready", message="Capture processed. Ready.")

    def request_command(self, text: str) -> None:
        if not self._auto_approve:
            self._approval.request(text)
            return
        if self._background_tasks:
            if self._task is not None and self._task.is_alive():
                raise BobCommandError("Bob is already working on a task")
            if self._activity is not None:
                self._activity.update(stage="running", message="Sending task to Bob automatically.")
            self._task = Thread(
                target=self._run_command, args=(text,), name="bob-session", daemon=True
            )
            self._task.start()
            return
        self._run_command(text)

    def _run_command(self, text: str) -> None:
        print("Voice: Running Bob automatically (no blink approval).", flush=True)
        try:
            self._runner.run(text, approved=True)
        except BobCommandError as error:
            if self._activity is not None:
                self._activity.update(stage="speaking", message=f"Bob failed: {error}")
            print(f"Voice: Bob failed: {error}", flush=True)
            try:
                self._speak(f"Bob could not complete the command: {error}")
            except SpeechPlaybackError as speech_error:
                print(f"Voice: Error narration failed: {speech_error}", flush=True)
            finally:
                if self._activity is not None:
                    self._activity.update(stage="error")

    def close(self) -> None:
        if self._task is not None:
            self._task.join(timeout=5)

    def type_text(self, text: str) -> None:
        self._typer.type_text(text)

    def cancel_pending(self) -> None:
        self._approval.cancel_pending()

    def cancel_listening(self) -> None:
        self._controller.cancel()
        self._approval.cancel_pending()
        if self._activity is not None and self._activity.snapshot()["stage"] == "recording":
            self._activity.update(stage="cancelled", message="Recording discarded on pause.")

    def confirm_bob_command(self) -> bool:
        return self._approval.confirm()

    def has_pending_command(self) -> bool:
        return self._approval.has_pending_command()
