"""Gaze stabilization and dwell timing, independent of camera and OS input."""

from collections import deque
from dataclasses import dataclass
from math import dist, isfinite
from statistics import median

from eyecontrol.gaze.one_euro import OneEuroFilter

Point = tuple[float, float]


@dataclass(frozen=True)
class MotionConfig:
    freeze_score: float = 0.45
    reopen_score: float = 0.25
    pre_blink_seconds: float = 0.08
    recovery_seconds: float = 0.15
    dead_zone: float = 8.0
    min_cutoff: float = 1.0
    beta: float = 0.01
    edge_margin: float = 0.0
    snap_radius: float = 0.0
    targets: tuple[Point, ...] = ()
    median_window: int = 1

    def __post_init__(self) -> None:
        numeric = [value for value in vars(self).values() if isinstance(value, (float, int))]
        if not all(isfinite(value) and value >= 0 for value in numeric):
            raise ValueError("motion settings must be finite and non-negative")
        if not 0 <= self.reopen_score < self.freeze_score <= 1 or self.min_cutoff <= 0:
            raise ValueError("invalid motion score thresholds or cutoff")
        if not all(isfinite(value) for point in self.targets for value in point):
            raise ValueError("snap targets must be finite")
        if type(self.median_window) is not int or not 1 <= self.median_window <= 15:
            raise ValueError("median window must be an integer from 1 to 15")


class GazeMotion:
    """Delay output to discard pre-blink artefacts; freeze and then re-arm on open eyes.

    The delay is intentional latency, not retroactive cursor movement. Samples newer
    than pre_blink_seconds are never emitted and are discarded at eyelid closure.
    """

    def __init__(self, width: int, height: int, config: MotionConfig | None = None) -> None:
        if width <= 0 or height <= 0:
            raise ValueError("screen dimensions must be positive")
        self.width, self.height = width, height
        self.config = config or MotionConfig()
        self.reset()

    def reset(self) -> None:
        self.position: Point | None = None
        self.frozen = True
        self._closed = False
        self._recover_until = 0.0
        self._history: deque[tuple[float, Point]] = deque(maxlen=512)
        self._recent: deque[Point] = deque(maxlen=self.config.median_window)
        self._filters = (
            OneEuroFilter(self.config.min_cutoff, self.config.beta),
            OneEuroFilter(self.config.min_cutoff, self.config.beta),
        )

    def update(self, gaze: Point | None, left: float, right: float, now: float) -> Point | None:
        if gaze is None or not all(isfinite(value) for value in (*gaze, left, right, now)):
            self.reset()
            return None
        score = max(left, right)
        if score >= self.config.freeze_score:
            self._closed = True
        elif self._closed and score <= self.config.reopen_score:
            self._closed = False
            self._recover_until = now + self.config.recovery_seconds
        if self._closed or now < self._recover_until:
            self.frozen = True
            self._history.clear()
            self._recent.clear()
            return self.position

        self._recent.append(gaze)
        robust = (
            median(point[0] for point in self._recent),
            median(point[1] for point in self._recent),
        )
        self._history.append((now, robust))
        candidate: tuple[float, Point] | None = None
        while self._history and self._history[0][0] <= now - self.config.pre_blink_seconds:
            candidate = self._history.popleft()
        if candidate is None:
            self.frozen = True
            return self.position
        timestamp, point = candidate
        smooth = tuple(
            axis.filter(value, timestamp) for axis, value in zip(self._filters, point, strict=True)
        )
        position = (
            max(0.0, min(self.width - 1.0, smooth[0])),
            max(0.0, min(self.height - 1.0, smooth[1])),
        )
        if self.config.targets and self.config.snap_radius:
            target = min(self.config.targets, key=lambda target: dist(position, target))
            if dist(position, target) <= self.config.snap_radius:
                position = target
        margin = self.config.edge_margin
        coordinates = []
        for value, limit in zip(position, (self.width - 1, self.height - 1), strict=True):
            value = max(0.0, min(float(limit), value))
            if margin and value <= margin:
                value = 0.0
            elif margin and value >= limit - margin:
                value = float(limit)
            coordinates.append(value)
        position = (coordinates[0], coordinates[1])
        if self.position is None or dist(self.position, position) > self.config.dead_zone:
            self.position = position
        self.frozen = False
        return self.position


class DwellClick:
    """One click per fixation; leaving the radius and cooldown re-arm it."""

    def __init__(self, seconds: float = 1.0, radius: float = 35.0, cooldown: float = 0.8) -> None:
        if not all(isfinite(value) and value > 0 for value in (seconds, radius, cooldown)):
            raise ValueError("dwell settings must be positive and finite")
        self.seconds, self.radius, self.cooldown = seconds, radius, cooldown
        self._blocked_until = 0.0
        self.reset()

    def reset(self) -> None:
        self.anchor: Point | None = None
        self._since: float | None = None
        self._fired = False
        self.progress = 0.0

    def suppress(self, now: float) -> None:
        self.reset()
        self._blocked_until = now + self.cooldown

    def update(self, point: Point | None, now: float) -> bool:
        if point is None:
            self.reset()
            return False
        if now < self._blocked_until:
            return False
        if self.anchor is None or dist(point, self.anchor) > self.radius:
            self.anchor, self._since = point, now
            self._fired = False
        assert self._since is not None
        self.progress = min(1.0, max(0.0, (now - self._since) / self.seconds))
        if self.progress >= 1 and not self._fired:
            self._fired = True
            self._blocked_until = now + self.cooldown
            return True
        return False
