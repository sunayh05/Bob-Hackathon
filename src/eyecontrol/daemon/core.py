"""Pure state machine and action arbitration for the main-thread camera loop."""

from dataclasses import dataclass
from enum import StrEnum

from eyecontrol.actions.blink import BlinkDetector, BlinkThresholds, Gesture
from eyecontrol.actions.head import HeadGestureDetector
from eyecontrol.actions.head_pointer import HeadPointer, HeadPointerConfig, MouthClick
from eyecontrol.daemon.motion import DwellClick, GazeMotion, MotionConfig, Point


class Mode(StrEnum):
    CURSOR = "cursor"
    LISTENING = "listening"
    PAUSED = "paused"


@dataclass(frozen=True)
class Action:
    method: str
    args: tuple[float | int | str, ...] = ()


class StateMachine:
    """Pausing stops listening; resuming always returns to cursor mode."""

    def __init__(self) -> None:
        self.mode = Mode.CURSOR

    def transition(self, method: str) -> tuple[Action, ...]:
        previous = self.mode
        if method == "pause":
            self.mode = Mode.PAUSED
        elif method == "resume":
            if self.mode == Mode.PAUSED:
                self.mode = Mode.CURSOR
        elif method == "start_listening" and self.mode != Mode.PAUSED:
            self.mode = Mode.LISTENING
        elif method == "stop_listening" and self.mode == Mode.LISTENING:
            self.mode = Mode.CURSOR
        if self.mode == previous:
            return ()
        if self.mode == Mode.LISTENING:
            return (Action("start_listening"),)
        if previous == Mode.LISTENING:
            return (Action("stop_listening"),)
        return ()

    def gesture(self, event: Gesture) -> tuple[Action, ...]:
        if event == Gesture.PAUSE_TRACKING:
            return self.transition("pause")
        if self.mode == Mode.PAUSED:
            return ()
        if event == Gesture.VERY_LONG_BLINK:
            return self.transition(
                "stop_listening" if self.mode == Mode.LISTENING else "start_listening"
            )
        if self.mode == Mode.CURSOR:
            if event == Gesture.LONG_BLINK:
                return (Action("click"),)
            if event in (Gesture.WINK_LEFT, Gesture.WINK_RIGHT):
                return (Action("click"),)
        return ()


class DaemonCore:
    """Consume calibrated screen coordinates and scores; return non-blocking action intents."""

    def __init__(
        self,
        width: int,
        height: int,
        calibrated: bool = False,
        motion: MotionConfig | None = None,
        blink: BlinkThresholds | None = None,
        dwell_seconds: float = 1.0,
        dwell_radius: float = 35.0,
        tracking_mode: str = "gaze",
        head_config: HeadPointerConfig | None = None,
    ) -> None:
        self.machine = StateMachine()
        self.motion = GazeMotion(width, height, motion)
        self.blink = BlinkDetector(blink)
        self.dwell = DwellClick(dwell_seconds, dwell_radius)
        self.calibrated = calibrated
        self.gaze: Point | None = None
        self.blink_state = "no face"
        self._last_frame: float | None = None
        self._click_after = 0.0
        self.generation = 0
        self.head = HeadGestureDetector()
        self.gaze_enabled = True
        self.last_command = "Ready"
        self.pause_reason = ""
        self.dry_run = False
        if tracking_mode not in ("head", "gaze"):
            raise ValueError("tracking mode must be head or gaze")
        self.tracking_mode = tracking_mode
        self.pointer = HeadPointer(width, height, head_config)
        self.mouth = MouthClick()

    def state(self) -> dict[str, object]:
        return {
            "mode": self.machine.mode.value,
            "paused": self.machine.mode == Mode.PAUSED,
            "pause_reason": self.pause_reason,
            "calibrated": self.calibrated,
            "gaze": list(self.gaze) if self.gaze is not None else None,
            "dwell_seconds": self.dwell.seconds,
            "gaze_enabled": self.gaze_enabled,
            "last_command": self.last_command,
            "dry_run": self.dry_run,
            "tracking_mode": self.tracking_mode,
            "tracking_enabled": self.gaze_enabled,
            "head_ready": self.pointer.neutral is not None,
            "mouth_open": self.mouth.open,
        }

    def transition(self, method: str, now: float, reason: str = "") -> tuple[Action, ...]:
        previous_mode = self.machine.mode
        actions = self.machine.transition(method)
        if method == "pause":
            self.pause_reason = reason or "Explicit pause request"
            if previous_mode != Mode.PAUSED:
                print(f"Paused: {self.pause_reason}", flush=True)
        elif method == "resume":
            self.pause_reason = ""
        self.generation += 1
        self.blink.reset()
        self.head.reset()
        self.motion.reset()
        self.pointer.reset()
        self.mouth.reset()
        self.gaze = None
        self.dwell.suppress(now)
        self.last_command = method.replace("_", " ")
        return actions

    def tracking_control(self, command: str, now: float) -> None:
        if command not in ("tracking on", "tracking off", "recenter tracking"):
            raise ValueError("unknown local tracking command")
        if command != "recenter tracking" and self.gaze_enabled == (command == "tracking on"):
            self.last_command = command.capitalize() + " (already set)"
            return
        if command != "recenter tracking":
            self.gaze_enabled = command == "tracking on"
        self.pointer.reset()
        self.mouth.reset()
        self.motion.reset()
        self.gaze = None
        self.generation += 1
        self.suppress_clicks(now)
        self.last_command = command.capitalize()

    def suppress_clicks(self, now: float) -> None:
        self.dwell.suppress(now)
        self._click_after = now + self.dwell.cooldown

    def frame(
        self,
        gaze: Point | None,
        scores: tuple[float, float] | None,
        now: float,
        *,
        approval_pending: bool = False,
        task_busy: bool = False,
        head_pose: tuple[float, float] | None = None,
        mouth_score: float | None = None,
        cursor_position: Point | None = None,
    ) -> tuple[Action, ...]:
        if self._last_frame is not None and now <= self._last_frame:
            raise ValueError("frame timestamps must increase")
        gap = self._last_frame is not None and now - self._last_frame > 0.5
        self._last_frame = now
        if scores is None or gap:
            self.blink.reset()
            self.head.reset()
            self.motion.reset()
            self.pointer.reset()
            self.mouth.reset()
            self.gaze = None
            self.dwell.suppress(now)
            self.blink_state = "no face" if scores is None else "reacquiring"
            self.generation += 1
            return ()
        left, right = scores
        events = self.blink.update(left, right, now)
        head_allowed = (
            self.machine.mode == Mode.CURSOR
            and not approval_pending
            and not task_busy
            and max(scores) < self.blink.thresholds.open_score
            and not events
        )
        head_event = self.head.update(
            head_pose if head_allowed and self.tracking_mode == "gaze" else None, now
        )
        self.blink_state = ", ".join(event.value for event in events) or (
            "eyes closed" if max(scores) >= self.motion.config.freeze_score else "eyes open"
        )
        if (
            (approval_pending or task_busy)
            and self.machine.mode == Mode.CURSOR
            and Gesture.PAUSE_TRACKING not in events
        ):
            if task_busy:
                self.pointer.reset()
            else:
                self.pointer.hold(now)
            self.mouth.reset()
            self.dwell.suppress(now)
            if not task_busy and any(
                event in (Gesture.LONG_BLINK, Gesture.VERY_LONG_BLINK) for event in events
            ):
                return (Action("confirm_bob"),)
            return ()
        previous_mode = self.machine.mode
        gesture_actions = tuple(
            action for event in events for action in self.machine.gesture(event)
        )
        if self.machine.mode != previous_mode:
            if self.machine.mode == Mode.PAUSED:
                self.pause_reason = (
                    f"Both eyes confidently closed for {self.blink.thresholds.pause_seconds:g}s"
                )
                print(f"Paused: {self.pause_reason}", flush=True)
            self.last_command = (
                "Paused"
                if self.machine.mode == Mode.PAUSED
                else "Recording started"
                if self.machine.mode == Mode.LISTENING
                else "Recording stopped"
            )
            self.generation += 1
            self.motion.reset()
            self.pointer.reset()
            self.mouth.reset()
            self.gaze = None
            self.dwell.suppress(now)
            return gesture_actions
        if self.tracking_mode == "head":
            return self._head_frame(
                head_pose,
                mouth_score,
                cursor_position,
                scores,
                now,
                blocked=approval_pending or task_busy,
            )
        if head_event is not None:
            self.generation += 1
            self.motion.reset()
            self.gaze = None
            self.suppress_clicks(now)
            if head_event == "nod":
                self.gaze_enabled = not self.gaze_enabled
                self.last_command = "Gaze ON" if self.gaze_enabled else "Gaze OFF"
                return ()
            self.last_command = "Switch to previous app"
            return (Action("switch_app"),)
        if self.machine.mode != Mode.CURSOR or not self.calibrated or not self.gaze_enabled:
            self.motion.reset()
            self.gaze = None
            self.dwell.reset()
            return ()
        position = self.motion.update(gaze, left, right, now)
        self.gaze = position
        if position is None:
            self.dwell.reset()
            return ()
        clicks = tuple(
            action for action in gesture_actions if action.method in {"click", "right_click"}
        )
        if clicks:
            self.dwell.suppress(now)
            if now < self._click_after:
                return ()
            self._click_after = now + self.dwell.cooldown
            click = clicks[0]
            if click.method == "click" and Gesture.LONG_BLINK in events:
                click = Action("confirm_bob")
            return (Action("move_to", position), click)
        if self.motion.frozen or events:
            self.dwell.suppress(now)
            return ()
        actions = [Action("move_to", position)]
        if self.dwell.update(position, now) and now >= self._click_after:
            self._click_after = now + self.dwell.cooldown
            actions.append(Action("click"))
        return tuple(actions)

    def _head_frame(
        self,
        pose: Point | None,
        mouth_score: float | None,
        cursor: Point | None,
        scores: tuple[float, float],
        now: float,
        *,
        blocked: bool,
    ) -> tuple[Action, ...]:
        if (
            blocked
            or self.machine.mode != Mode.CURSOR
            or not self.gaze_enabled
            or pose is None
            or mouth_score is None
            or cursor is None
        ):
            self.pointer.hold(now)
            self.mouth.reset()
            if pose is None:
                self.pointer.reset()
                self.generation += 1
            self.gaze = None
            return ()
        if self.blink.eyes_closed:
            self.pointer.hold(now)
            self.mouth.reset()
            return ()
        click = self.mouth.update(mouth_score, now)
        if self.mouth.open:
            self.pointer.hold(now)
            return ()
        if click and self.pointer.neutral is not None and now >= self._click_after:
            self.pointer.hold(now)
            self._click_after = now + 0.8
            self.last_command = "Mouth click"
            return (Action("click"),)
        position = self.pointer.update(pose, now, cursor)
        self.gaze = position
        if position is None:
            self.mouth.reset()
            return ()
        return (Action("move_to", position),)
