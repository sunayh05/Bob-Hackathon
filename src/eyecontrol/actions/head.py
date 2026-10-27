"""Neutral-relative head gestures with return-to-center and cooldown."""

from collections.abc import Sequence
from math import atan2, degrees, hypot, isfinite


def head_angles(landmarks: Sequence[Sequence[float]]) -> tuple[float, float]:
    """Approximate yaw/pitch from nose relative to eye centers, not pixel translation."""
    left, right, nose = landmarks[33], landmarks[263], landmarks[1]
    center = tuple((left[axis] + right[axis]) / 2 for axis in range(3))
    width = hypot(right[0] - left[0], right[1] - left[1])
    if width < 1e-6:
        raise ValueError("head pose requires separated eye corners")
    return (
        degrees(atan2(nose[0] - center[0], width)),
        degrees(atan2(nose[1] - center[1], width)),
    )


class HeadGestureDetector:
    """Require neutral warmup, an excursion, then return within 1.5 seconds."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._neutral: tuple[float, float] | None = None
        self._ready_at = 0.0
        self._last: float | None = None
        self._armed: tuple[str, float] | None = None
        self._cooldown = 0.0

    def update(self, pose: tuple[float, float] | None, now: float) -> str | None:
        if pose is None or not all(isfinite(value) for value in (*pose, now)):
            self.reset()
            return None
        if self._last is not None and (now <= self._last or now - self._last > 0.5):
            self.reset()
        self._last = now
        if self._neutral is None:
            self._neutral = pose
            self._ready_at = now + 1.0
            return None
        yaw, pitch = (pose[axis] - self._neutral[axis] for axis in range(2))
        if now < self._ready_at or now < self._cooldown:
            return None
        if self._armed is not None:
            gesture, started = self._armed
            if now - started > 1.5:
                self._armed = None
                self._cooldown = now + 1.0
            elif abs(yaw) < 4 and abs(pitch) < 4:
                self._armed = None
                self._cooldown = now + 2.0
                if now - started >= 0.15:
                    return gesture
            return None
        if abs(pitch) >= 10 and abs(yaw) < 6:
            self._armed = ("nod", now)
        elif abs(yaw) >= 12 and abs(pitch) < 6:
            self._armed = ("shake", now)
        return None
