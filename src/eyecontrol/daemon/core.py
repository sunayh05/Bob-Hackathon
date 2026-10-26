"""Pure state machine and action arbitration for the main-thread camera loop."""

from dataclasses import dataclass
from enum import StrEnum

from eyecontrol.actions.blink import BlinkDetector, BlinkThresholds, Gesture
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
            if event == Gesture.WINK_RIGHT:
                return (Action("right_click"),)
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

    def state(self) -> dict[str, object]:
        return {
            "mode": self.machine.mode.value,
            "paused": self.machine.mode == Mode.PAUSED,
            "calibrated": self.calibrated,
            "gaze": list(self.gaze) if self.gaze is not None else None,
            "dwell_seconds": self.dwell.seconds,
        }

    def transition(self, method: str, now: float) -> tuple[Action, ...]:
        actions = self.machine.transition(method)
        self.generation += 1
        self.blink.reset()
        self.motion.reset()
        self.gaze = None
        self.dwell.suppress(now)
        return actions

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
    ) -> tuple[Action, ...]:
        if self._last_frame is not None and now <= self._last_frame:
            raise ValueError("frame timestamps must increase")
        gap = self._last_frame is not None and now - self._last_frame > 0.5
        self._last_frame = now
        if scores is None or gap:
            self.blink.reset()
            self.motion.reset()
            self.gaze = None
            self.dwell.suppress(now)
            self.blink_state = "no face" if scores is None else "reacquiring"
            self.generation += 1
            return ()
        left, right = scores
        events = self.blink.update(left, right, now)
        self.blink_state = ", ".join(event.value for event in events) or (
            "eyes closed" if max(scores) >= self.motion.config.freeze_score else "eyes open"
        )
        if (
            (approval_pending or task_busy)
            and self.machine.mode == Mode.CURSOR
            and Gesture.PAUSE_TRACKING not in events
        ):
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
            self.generation += 1
            self.motion.reset()
            self.gaze = None
            self.dwell.suppress(now)
            return gesture_actions
        if self.machine.mode != Mode.CURSOR or not self.calibrated:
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
            if click.method == "click":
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
