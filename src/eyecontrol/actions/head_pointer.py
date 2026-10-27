"""Rotation-based velocity steering and deliberately re-armed mouth clicks."""

from dataclasses import dataclass
from math import atan2, degrees, exp, hypot, isfinite

import numpy as np
from numpy.typing import ArrayLike

from eyecontrol.daemon.motion import Point


def rotation_angles(matrix: ArrayLike) -> Point:
    """Extract yaw and pitch from MediaPipe's canonical-to-detected face transform."""
    transform = np.asarray(matrix, dtype=float)
    if transform.shape != (4, 4) or not np.isfinite(transform).all():
        raise ValueError("head rotation requires a finite 4x4 transformation")
    # Remove scale before extracting angles; translation never contributes to steering.
    left, _, right = np.linalg.svd(transform[:3, :3])
    rotation = left @ right
    return (
        degrees(atan2(-rotation[2, 0], hypot(rotation[0, 0], rotation[1, 0]))),
        degrees(atan2(rotation[2, 1], rotation[2, 2])),
    )


@dataclass(frozen=True)
class HeadPointerConfig:
    dead_zone_degrees: float = 3.0
    speed: float = 45.0
    max_speed: float = 900.0
    smoothing_seconds: float = 0.12
    neutral_seconds: float = 1.0

    def __post_init__(self) -> None:
        if not all(isfinite(value) and value > 0 for value in vars(self).values()):
            raise ValueError("head pointer settings must be finite and positive")


class HeadPointer:
    def __init__(self, width: int, height: int, config: HeadPointerConfig | None = None) -> None:
        self.width, self.height = width, height
        self.config = config or HeadPointerConfig()
        self.reset()

    def reset(self) -> None:
        self.neutral: Point | None = None
        self.position: Point | None = None
        self._candidate: Point | None = None
        self._since = 0.0
        self._last: float | None = None
        self._smooth: Point | None = None
        self.frozen = True

    def hold(self, now: float) -> None:
        self._last = now
        self._smooth = None
        self.frozen = True
        if self.neutral is None:
            self._candidate = None

    def update(self, pose: Point | None, now: float, cursor: Point) -> Point | None:
        if pose is None or not all(isfinite(v) for v in (*pose, now, *cursor)):
            self.reset()
            return None
        elapsed = 0.0 if self._last is None else now - self._last
        if elapsed < 0 or elapsed > 0.5:
            self.reset()
            elapsed = 0
        self._last = now
        if self.neutral is None:
            if (
                self._candidate is None
                or hypot(pose[0] - self._candidate[0], pose[1] - self._candidate[1]) > 2
            ):
                self._candidate, self._since = pose, now
            if now - self._since < self.config.neutral_seconds:
                return None
            self.neutral = self._candidate
            self.position = cursor
        assert self.position is not None
        if self._smooth is None:
            self._smooth = pose
        alpha = 1 - exp(-elapsed / self.config.smoothing_seconds)
        smoothed = tuple(
            old + alpha * (new - old) for old, new in zip(self._smooth, pose, strict=True)
        )
        self._smooth = (smoothed[0], smoothed[1])
        coordinates = []
        for angle, neutral, position, limit in zip(
            self._smooth,
            self.neutral,
            self.position,
            (self.width - 1, self.height - 1),
            strict=True,
        ):
            delta = angle - neutral
            magnitude = max(0, abs(delta) - self.config.dead_zone_degrees)
            velocity = min(self.config.max_speed, magnitude * self.config.speed)
            velocity *= 1 if delta >= 0 else -1
            coordinates.append(max(0.0, min(float(limit), position + velocity * min(elapsed, 0.1))))
        self.position = (coordinates[0], coordinates[1])
        self.frozen = False
        return self.position


class MouthClick:
    """One click on release of a 0.35–1.5 s opening; closed mouth re-arms."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.open = False
        self._armed = False
        self._since = 0.0
        self._closed_since: float | None = None
        self._cooldown = 0.0

    def update(self, score: float | None, now: float) -> bool:
        if score is None or not isfinite(score) or not 0 <= score <= 1:
            self.reset()
            return False
        if not self.open and score >= 0.55:
            self.open, self._since = True, now
            self._closed_since = None
        elif self.open and score <= 0.25:
            self.open = False
            duration = now - self._since
            clicked = self._armed and 0.35 <= duration <= 1.5 and now >= self._cooldown
            self._armed = False
            self._closed_since = now
            if clicked:
                self._cooldown = now + 0.8
            return clicked
        elif not self.open and score <= 0.25:
            if self._closed_since is None:
                self._closed_since = now
            if now - self._closed_since >= 0.4:
                self._armed = True
        return False
