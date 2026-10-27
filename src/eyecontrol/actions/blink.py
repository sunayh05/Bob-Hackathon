"""Camera- and platform-independent blink and wink event detection."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite


class Gesture(StrEnum):
    BLINK = "blink"
    LONG_BLINK = "long_blink"
    WINK_LEFT = "wink_left"
    WINK_RIGHT = "wink_right"
    VERY_LONG_BLINK = "very_long_blink"
    PAUSE_TRACKING = "pause_tracking"


@dataclass(frozen=True)
class BlinkThresholds:
    """Duration thresholds in seconds; overlapping closures override the legacy bilateral window."""

    close_score: float = 0.50
    open_score: float = 0.30
    long_blink_seconds: float = 0.45
    wink_min_seconds: float = 0.12
    bilateral_window_seconds: float = 0.10
    very_long_blink_seconds: float = 1.5
    pause_seconds: float = 3.0

    def __post_init__(self) -> None:
        values = vars(self).values()
        if not all(isfinite(value) for value in values):
            raise ValueError("blink thresholds must be finite")
        if not 0 <= self.open_score < self.close_score <= 1:
            raise ValueError("blink scores must satisfy 0 <= open < close <= 1")
        if not 0 < self.long_blink_seconds < self.very_long_blink_seconds < self.pause_seconds:
            raise ValueError("blink durations must satisfy 0 < long < very long < pause")
        if self.wink_min_seconds < 0 or self.bilateral_window_seconds < 0:
            raise ValueError("wink and bilateral windows must be non-negative")


class BlinkDetector:
    """Emit gesture events from MediaPipe eyeBlinkLeft/eyeBlinkRight scores."""

    def __init__(self, thresholds: BlinkThresholds | None = None) -> None:
        self.thresholds = thresholds or BlinkThresholds()
        self._closed = {"left": False, "right": False}
        self._closed_since: dict[str, float | None] = {"left": None, "right": None}
        self._bilateral_start: float | None = None
        self._last_timestamp: float | None = None
        self._pause_emitted = False
        self._pause_start: float | None = None
        self._last_confident_closure: float | None = None
        self.last_closure_seconds = 0.0

    @property
    def eyes_closed(self) -> bool:
        return any(self._closed.values())

    @property
    def closure_seconds(self) -> float:
        """Elapsed bilateral closure measured from uninterrupted tracking."""
        if self._bilateral_start is None or self._last_timestamp is None:
            return 0.0
        return self._last_timestamp - self._bilateral_start

    def reset(self) -> None:
        """Discard a partial gesture after tracking loss or a safety transition."""
        self.__init__(self.thresholds)

    def update(
        self,
        eye_blink_left: float,
        eye_blink_right: float,
        timestamp: float,
    ) -> tuple[Gesture, ...]:
        """Return completed gestures; timestamps are monotonic seconds."""
        if not all(isfinite(value) for value in (eye_blink_left, eye_blink_right, timestamp)):
            raise ValueError("blink input must be finite")
        if not 0 <= eye_blink_left <= 1 or not 0 <= eye_blink_right <= 1:
            raise ValueError("blink scores must be in [0, 1]")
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
        if len(starts) == 2:
            if self._bilateral_start is None:
                self._bilateral_start = min(starts)

        confidently_closed = min(scores.values()) >= self.thresholds.close_score
        pause_duration = 0.0 if self._pause_start is None else timestamp - self._pause_start
        release_completes_pause = (
            not any(self._closed.values())
            and self._last_confident_closure is not None
            and timestamp - self._last_confident_closure <= 0.15
            and pause_duration >= self.thresholds.pause_seconds
        )
        if confidently_closed:
            if self._pause_start is None:
                self._pause_start = timestamp
            self._last_confident_closure = timestamp
        elif not release_completes_pause:
            self._pause_start = None
            self._last_confident_closure = None

        events: list[Gesture] = []
        if self._bilateral_start is not None:
            duration = timestamp - self._bilateral_start
            if (
                (confidently_closed or release_completes_pause)
                and pause_duration >= self.thresholds.pause_seconds
                and not self._pause_emitted
            ):
                self.last_closure_seconds = duration
                self._pause_emitted = True
                self._pause_start = None
                self._last_confident_closure = None
                return (Gesture.PAUSE_TRACKING,)
            if not any(self._closed.values()):
                self.last_closure_seconds = duration
                if self._pause_emitted:
                    self._pause_emitted = False
                elif duration >= self.thresholds.pause_seconds:
                    # Ambiguous overlong closures are neither pause nor recording commands.
                    pass
                elif duration >= self.thresholds.very_long_blink_seconds:
                    events.append(Gesture.VERY_LONG_BLINK)
                elif duration >= self.thresholds.long_blink_seconds:
                    events.append(Gesture.LONG_BLINK)
                else:
                    events.append(Gesture.BLINK)
                self._bilateral_start = None
                self._pause_start = None
                self._last_confident_closure = None
            return tuple(events)

        for side, duration in released:
            if duration >= self.thresholds.wink_min_seconds:
                events.append(Gesture.WINK_LEFT if side == "left" else Gesture.WINK_RIGHT)
        return tuple(events)
