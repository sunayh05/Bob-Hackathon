"""Camera- and platform-independent blink and wink event detection."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Gesture(StrEnum):
    BLINK = "blink"
    LONG_BLINK = "long_blink"
    WINK_LEFT = "wink_left"
    WINK_RIGHT = "wink_right"


@dataclass(frozen=True)
class BlinkThresholds:
    close_score: float = 0.65
    open_score: float = 0.40
    long_blink_seconds: float = 0.45
    wink_min_seconds: float = 0.12
    bilateral_window_seconds: float = 0.10


class BlinkDetector:
    """Emit gesture events from MediaPipe eyeBlinkLeft/eyeBlinkRight scores."""

    def __init__(self, thresholds: BlinkThresholds | None = None) -> None:
        self.thresholds = thresholds or BlinkThresholds()
        self._closed = {"left": False, "right": False}
        self._closed_since: dict[str, float | None] = {"left": None, "right": None}
        self._bilateral_start: float | None = None
        self._last_timestamp: float | None = None

    def update(
        self,
        eye_blink_left: float,
        eye_blink_right: float,
        timestamp: float,
    ) -> tuple[Gesture, ...]:
        """Return completed gestures; timestamps are monotonic seconds."""
        if self._last_timestamp is not None and timestamp < self._last_timestamp:
            raise ValueError("timestamps must be monotonic")
        self._last_timestamp = timestamp

        scores = {"left": eye_blink_left, "right": eye_blink_right}
        released: list[tuple[str, float]] = []
        for side, score in scores.items():
            if not self._closed[side] and score >= self.thresholds.close_score:
                self._closed[side] = True
                self._closed_since[side] = timestamp
            elif self._closed[side] and score <= self.thresholds.open_score:
                started = self._closed_since[side]
                if started is not None:
                    released.append((side, timestamp - started))
                self._closed[side] = False
                self._closed_since[side] = None

        starts = [value for value in self._closed_since.values() if value is not None]
        if (
            len(starts) == 2
            and abs(starts[0] - starts[1]) <= self.thresholds.bilateral_window_seconds
        ):
            if self._bilateral_start is None:
                self._bilateral_start = min(starts)

        events: list[Gesture] = []
        if self._bilateral_start is not None:
            if not any(self._closed.values()):
                duration = timestamp - self._bilateral_start
                if duration >= self.thresholds.long_blink_seconds:
                    events.append(Gesture.LONG_BLINK)
                else:
                    events.append(Gesture.BLINK)
                self._bilateral_start = None
            return tuple(events)

        for side, duration in released:
            if duration >= self.thresholds.wink_min_seconds:
                events.append(Gesture.WINK_LEFT if side == "left" else Gesture.WINK_RIGHT)
        return tuple(events)
