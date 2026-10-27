"""Bounded action worker; camera frames never wait for OS or voice operations."""

from dataclasses import dataclass, field
from math import isfinite
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread
from time import monotonic
from typing import Any, Protocol

from eyecontrol.actions.cursor import Cursor
from eyecontrol.daemon.activity import TaskActivity
from eyecontrol.daemon.core import Action, DaemonCore, Mode
from eyecontrol.daemon.motion import Point
from eyecontrol.daemon.notes import NotesStore
from eyecontrol.daemon.screen_context import ScreenContext


class VoiceController(Protocol):
    """Hooks run serially on the action worker, never on the camera thread."""

    def start(self) -> None: ...
    def stop(self) -> None: ...
    def type_text(self, text: str) -> None: ...
    def confirm_bob_command(self) -> bool: ...
    def cancel_pending(self) -> None: ...
    def cancel_listening(self) -> None: ...
    def has_pending_command(self) -> bool: ...
    def request_command(self, text: str) -> None: ...


class NoOpVoiceController:
    """No recording, speech recognition, or typing; replace through dependency injection."""

    def start(self) -> None:
        pass

    def request_command(self, text: str) -> None:
        raise ValueError("voice is disabled; restart with --enable-voice")

    def stop(self) -> None:
        pass

    def type_text(self, text: str) -> None:
        pass

    def confirm_bob_command(self) -> bool:
        return False

    def has_pending_command(self) -> bool:
        return False

    def cancel_pending(self) -> None:
        pass

    def cancel_listening(self) -> None:
        self.stop()


class DaemonCursor(Cursor, Protocol):
    def scroll(self, dy: int) -> None: ...
    def switch_app(self) -> None: ...


@dataclass
class _Job:
    actions: tuple[Action, ...]
    generation: int
    created: float
    from_gaze: bool = False
    done: Event = field(default_factory=Event)
    cancelled: bool = False
    error: str | None = None


class DaemonService:
    """Share pure state under a short lock; perform side effects outside that lock.

    Pause cannot interrupt an OS call already in progress. It invalidates every
    queued input action; the worker rechecks safety before each individual call.
    """

    def __init__(
        self,
        core: DaemonCore,
        cursor: DaemonCursor,
        voice: VoiceController | None = None,
        queue_size: int = 64,
        request_timeout: float = 2.0,
        activity: TaskActivity | None = None,
        notes: NotesStore | None = None,
        screen_context: ScreenContext | None = None,
    ) -> None:
        self.core, self.cursor = core, cursor
        self.voice = voice or NoOpVoiceController()
        self.request_timeout = request_timeout
        self.activity = activity
        self.notes = notes
        self.screen_context = screen_context
        self._lock = Lock()
        self._jobs: Queue[_Job] = Queue(maxsize=queue_size)
        self._latest_move: _Job | None = None
        self._closed = Event()
        self.last_error: str | None = None
        self._worker = Thread(target=self._work, name="bob-actions", daemon=True)

    def start(self) -> None:
        self._worker.start()

    def task_allowed(self) -> bool:
        with self._lock:
            return not self._closed.is_set() and self.core.machine.mode != Mode.PAUSED

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(
                self.core.state(),
                dwell_progress=self.core.dwell.progress,
                blink_state=self.core.blink_state,
                frozen=(
                    self.core.pointer.frozen
                    if self.core.tracking_mode == "head"
                    else self.core.motion.frozen
                ),
                last_error=self.last_error,
                approval_pending=self.voice.has_pending_command(),
                closure_seconds=self.core.blink.closure_seconds,
                last_closure_seconds=self.core.blink.last_closure_seconds,
                task_busy=self.activity.busy() if self.activity is not None else False,
            )

    def frame(
        self,
        gaze: Point | None,
        scores: tuple[float, float] | None,
        now: float,
        head_pose: tuple[float, float] | None = None,
        mouth_score: float | None = None,
        cursor_position: Point | None = None,
    ) -> None:
        with self._lock:
            previous_mode = self.core.machine.mode
            actions = self.core.frame(
                gaze,
                scores,
                now,
                approval_pending=self.voice.has_pending_command(),
                task_busy=self.activity.busy() if self.activity is not None else False,
                head_pose=head_pose,
                mouth_score=mouth_score,
                cursor_position=cursor_position,
            )
            if previous_mode != Mode.PAUSED and self.core.machine.mode == Mode.PAUSED:
                self.voice.cancel_pending()
            if not actions:
                if self.core.tracking_mode == "head":
                    self._latest_move = None
                return
            job = _Job(actions, self.core.generation, now, from_gaze=True)
            if len(actions) == 1 and actions[0].method == "move_to":
                self._latest_move = job
                return
            self._latest_move = None
            try:
                self._jobs.put_nowait(job)
            except Full:
                self.last_error = "Action queue full; paused for safety"
                self.core.transition("pause", now, self.last_error)

    def tracking_control(self, command: str) -> None:
        """Local control, safe to call from the voice worker without queue deadlock."""
        with self._lock:
            self.core.tracking_control(command, monotonic())
            self._latest_move = None
        if self.activity is not None:
            self.activity.update(message=command.capitalize())

    def toggle_pause(self, source: str = "Pause hotkey") -> None:
        with self._lock:
            method = "resume" if self.core.machine.mode == Mode.PAUSED else "pause"
            self.core.transition(method, monotonic(), source)
            if method == "resume":
                self.last_error = None
            self._latest_move = None
            if method == "pause":
                self.voice.cancel_pending()

    def toggle_listening(self) -> None:
        with self._lock:
            if self.core.machine.mode == Mode.PAUSED:
                raise ValueError("daemon is paused; resume before starting voice")
            if self.activity is not None and self.activity.busy():
                raise ValueError("wait for the active voice or Bob operation to finish")
            method = (
                "stop_listening" if self.core.machine.mode == Mode.LISTENING else "start_listening"
            )
            self.core.transition(method, monotonic())
            self._latest_move = None

    def queue_command(self, text: str) -> None:
        """Queue a dashboard preset; this never grants execution approval."""
        with self._lock:
            if self._closed.is_set() or self.core.machine.mode != Mode.CURSOR:
                raise ValueError("finish recording or resume before choosing a task")
            if self.voice.has_pending_command():
                raise ValueError("approve or cancel the pending task first")
            if self.activity is not None and self.activity.busy():
                raise ValueError("wait for the active operation to finish")
            self.core.suppress_clicks(monotonic())
            self.core.generation += 1
            self._latest_move = None
            job = _Job((Action("request_command", (text,)),), self.core.generation, monotonic())
            try:
                self._jobs.put_nowait(job)
            except Full as error:
                raise ValueError("action queue full; task not queued") from error
            if self.activity is not None:
                self.activity.update(stage="queued", message="Demo task queued.")

    def request(self, method: str, params: dict[str, Any]) -> object:
        if self._closed.is_set():
            raise ValueError("daemon is stopping")
        if method == "screen_context":
            if params or self.screen_context is None:
                raise ValueError("Screen context is not configured or request has arguments")
            if not self.task_allowed():
                raise ValueError("Screen context unavailable while paused or closed")
            return self.screen_context.snapshot()
        # Notes never wait on the action worker: Bob may be running on that worker.
        if method == "save_note":
            if self.notes is None:
                raise ValueError("notes storage is not configured")
            if set(params) != {"title", "body", "source_url"}:
                raise ValueError("save_note requires title, body and source_url")
            with self._lock:
                if self.core.machine.mode == Mode.PAUSED:
                    raise ValueError("daemon paused; note not saved")
            try:
                note = self.notes.add(params["title"], params["body"], params["source_url"])
            except OSError as error:
                raise ValueError(f"Could not save note: {error}") from error
            if self.activity is not None:
                self.activity.update(message=f"Note saved: {note['title']}")
            return {"id": note["id"], "title": note["title"]}
        arguments = self._validate(method, params)
        with self._lock:
            if method == "get_state":
                return self.core.state()
            if method == "show_command":
                self.core.last_command = str(arguments[0])
                if self.activity is not None:
                    self.activity.update(message=str(arguments[0]))
                return True
            if method == "set_dwell_time":
                self.core.dwell.seconds = float(arguments[0])
                self.core.dwell.suppress(monotonic())
                return True
            if method in {"pause", "resume", "start_listening", "stop_listening"}:
                if method == "start_listening" and self.core.machine.mode == Mode.PAUSED:
                    raise ValueError("daemon is paused; resume first")
                self.core.transition(method, monotonic(), "Pause requested by dashboard or MCP")
                if method == "resume":
                    self.last_error = None
                self._latest_move = None
                if method == "pause":
                    self.voice.cancel_pending()
                if method in {"pause", "resume"}:
                    return True
                actions = (Action(method),)
            else:
                if self.core.machine.mode == Mode.PAUSED:
                    raise ValueError("daemon is paused; input refused")
                if method in {"move_to", "click", "right_click", "scroll"}:
                    if self.core.machine.mode != Mode.CURSOR:
                        raise ValueError("cursor input is disabled while listening")
                self.core.suppress_clicks(monotonic())
                self.core.generation += 1
                self._latest_move = None
                actions = (Action(method, arguments),)
            job = _Job(actions, self.core.generation, monotonic())
            try:
                self._jobs.put_nowait(job)
            except Full as error:
                self.core.transition("pause", monotonic(), "Action queue full")
                raise ValueError("action queue full; daemon paused") from error
        if not job.done.wait(self.request_timeout):
            job.cancelled = True
            raise ValueError(
                "action timed out; queued action cancelled, in-flight action may finish"
            )
        if job.error:
            raise ValueError(job.error)
        return True

    def _validate(self, method: str, params: dict[str, Any]) -> tuple[Any, ...]:
        fields = {
            "get_state": (),
            "show_command": ("text",),
            "move_to": ("x", "y"),
            "click": (),
            "right_click": (),
            "scroll": ("dy",),
            "type_text": ("text",),
            "start_listening": (),
            "stop_listening": (),
            "pause": (),
            "resume": (),
            "set_dwell_time": ("seconds",),
        }
        if method not in fields:
            raise ValueError(f"unknown method: {method}")
        if set(params) != set(fields[method]):
            raise ValueError(f"{method} requires exactly {fields[method]}")
        values = tuple(params[name] for name in fields[method])
        if method in {"type_text", "show_command"}:
            if not isinstance(values[0], str) or len(values[0]) > 4096:
                raise ValueError("text must be a string of at most 4096 characters")
        elif values:
            if not all(type(value) in (int, float) and isfinite(value) for value in values):
                raise ValueError("numeric parameters must be finite numbers, not booleans")
            if method == "move_to":
                if not (
                    0 <= values[0] < self.core.motion.width
                    and 0 <= values[1] < self.core.motion.height
                ):
                    raise ValueError("coordinates outside primary screen bounds")
                return tuple(int(value) for value in values)
            if method == "scroll" and (type(values[0]) is not int or abs(values[0]) > 1000):
                raise ValueError("dy must be an integer in [-1000, 1000]")
            if method == "set_dwell_time" and not 0.2 <= values[0] <= 10:
                raise ValueError("seconds must be in [0.2, 10]")
        return values

    def _work(self) -> None:
        listening = False
        while not self._closed.is_set():
            try:
                with self._lock:
                    wanted = self.core.machine.mode == Mode.LISTENING
                if listening != wanted:
                    if wanted:
                        self.voice.start()
                    else:
                        with self._lock:
                            paused = self.core.machine.mode == Mode.PAUSED
                        if paused:
                            self.voice.cancel_listening()
                        else:
                            self.voice.stop()
                    listening = wanted
                try:
                    job = self._jobs.get(timeout=0.02)
                except Empty:
                    with self._lock:
                        job, self._latest_move = self._latest_move, None
                    if job is None:
                        continue
                try:
                    for action in job.actions:
                        with self._lock:
                            valid = (
                                job.generation == self.core.generation
                                and self.core.machine.mode != Mode.PAUSED
                            )
                            if action.method == "stop_listening":
                                valid = True
                            if job.from_gaze and monotonic() - job.created > 0.3:
                                valid = False
                        if job.cancelled or not valid:
                            raise ValueError("action cancelled by state change or stale tracking")
                        if action.method == "start_listening":
                            if not listening:
                                self.voice.start()
                                listening = True
                        elif action.method == "stop_listening":
                            if listening:
                                self.voice.stop()
                                listening = False
                        elif action.method == "type_text":
                            self.voice.type_text(str(action.args[0]))
                        elif action.method == "request_command":
                            self.voice.request_command(str(action.args[0]))
                        elif action.method == "confirm_bob":
                            if not self.voice.confirm_bob_command():
                                with self._lock:
                                    still_valid = (
                                        not job.cancelled
                                        and job.generation == self.core.generation
                                        and self.core.machine.mode != Mode.PAUSED
                                    )
                                if still_valid:
                                    self.cursor.click()
                        elif action.method == "move_to":
                            self.cursor.move_to(int(action.args[0]), int(action.args[1]))
                        elif action.method == "click":
                            self.cursor.click()
                        elif action.method == "right_click":
                            self.cursor.right_click()
                        elif action.method == "scroll":
                            self.cursor.scroll(int(action.args[0]))
                        elif action.method == "switch_app":
                            self.cursor.switch_app()
                        if action.method in {"click", "right_click", "switch_app", "confirm_bob"}:
                            with self._lock:
                                self.core.last_command = {
                                    "click": "Left click",
                                    "right_click": "Right click",
                                    "switch_app": "Previous app",
                                    "confirm_bob": "Blink action processed",
                                }[action.method]
                except Exception as error:
                    job.error = str(error)
                    if self.activity is not None and any(
                        action.method == "request_command" for action in job.actions
                    ):
                        self.activity.update(
                            stage="cancelled", message=f"Dashboard task was not started: {error}"
                        )
                    if not isinstance(error, ValueError):
                        with self._lock:
                            self.last_error = f"Action backend failed: {error}"
                            self.core.transition("pause", monotonic(), self.last_error)
                        raise
                finally:
                    job.done.set()
            except Exception as error:
                with self._lock:
                    self.last_error = f"Action backend failed: {error}"
                    self.core.transition("pause", monotonic(), self.last_error)
                if self.activity is not None:
                    self.activity.update(stage="error", message=f"Action backend failed: {error}")
                self._closed.wait(0.05)
        try:
            self.voice.stop()
        except Exception as error:
            self.last_error = f"Voice shutdown failed: {error}"

    def close(self) -> None:
        with self._lock:
            self.core.transition("pause", monotonic(), "Daemon shutting down")
        self._closed.set()
        if self._worker.is_alive():
            self._worker.join(timeout=self.request_timeout)
