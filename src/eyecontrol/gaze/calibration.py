"""Nine-point sample collection and polynomial gaze-to-screen regression."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import ArrayLike


@dataclass(frozen=True)
class CalibrationSample:
    features: tuple[float, ...]
    target: tuple[float, float]
    point_index: int


class CalibrationCollector:
    """Collect a fixed number of samples at each target, skipping settling frames."""

    def __init__(self, samples_per_point: int = 30, discard_frames: int = 5) -> None:
        if samples_per_point <= 0 or discard_frames < 0:
            raise ValueError("sample count must be positive and discarded frames non-negative")
        self.samples_per_point = samples_per_point
        self.discard_frames = discard_frames
        self.samples: list[CalibrationSample] = []
        self._point_index = 0
        self._frames_seen = 0
        self._accepted = 0

    @property
    def point_index(self) -> int:
        return self._point_index

    @property
    def complete(self) -> bool:
        return self._point_index >= 9

    def add_sample(self, features: ArrayLike, target: tuple[float, float]) -> bool:
        """Consume a face sample; return true when the current point is complete."""
        if self.complete:
            return True
        self._frames_seen += 1
        if self._frames_seen <= self.discard_frames:
            return False
        self.samples.append(
            CalibrationSample(
                tuple(float(value) for value in np.asarray(features, dtype=float).reshape(-1)),
                target,
                self._point_index,
            )
        )
        self._accepted += 1
        if self._accepted >= self.samples_per_point:
            self._point_index += 1
            self._frames_seen = 0
            self._accepted = 0
            return True
        return False


def nine_point_targets(
    width: int, height: int, margin: float = 0.1
) -> tuple[tuple[float, float], ...]:
    """Return a row-major 3x3 grid inset from screen edges by margin fraction."""
    if width <= 0 or height <= 0 or not 0 <= margin < 0.5:
        raise ValueError("screen dimensions must be positive and margin in [0, 0.5)")
    xs = (margin * (width - 1), 0.5 * (width - 1), (1 - margin) * (width - 1))
    ys = (margin * (height - 1), 0.5 * (height - 1), (1 - margin) * (height - 1))
    return tuple((x, y) for y in ys for x in xs)


class GazeCalibration:
    """Least-squares quadratic feature mapper with persisted screen dimensions."""

    def __init__(self, screen_width: int, screen_height: int) -> None:
        if screen_width <= 0 or screen_height <= 0:
            raise ValueError("screen dimensions must be positive")
        self.screen_width = screen_width
        self.screen_height = screen_height
        self.coefficients: np.ndarray | None = None
        self.feature_count: int | None = None

    @staticmethod
    def _polynomial(features: np.ndarray) -> np.ndarray:
        values = np.atleast_2d(np.asarray(features, dtype=float))
        quadratic = [
            values[:, first] * values[:, second]
            for first in range(values.shape[1])
            for second in range(first, values.shape[1])
        ]
        return np.column_stack((np.ones(values.shape[0]), values, *quadratic))

    def fit(self, features: ArrayLike, targets: ArrayLike) -> None:
        inputs = np.asarray(features, dtype=float)
        outputs = np.asarray(targets, dtype=float)
        if inputs.ndim != 2 or outputs.shape != (inputs.shape[0], 2) or inputs.shape[0] < 2:
            raise ValueError("features must be NxD and targets must be Nx2 with at least two rows")
        self.coefficients, *_ = np.linalg.lstsq(self._polynomial(inputs), outputs, rcond=None)
        self.feature_count = inputs.shape[1]

    def predict(self, features: ArrayLike) -> tuple[float, float]:
        if self.coefficients is None or self.feature_count is None:
            raise RuntimeError("calibration has not been fitted")
        values = np.asarray(features, dtype=float)
        if values.shape != (self.feature_count,):
            raise ValueError(f"expected {self.feature_count} features, got {values.shape}")
        prediction = self._polynomial(values)[0] @ self.coefficients
        x = float(np.clip(prediction[0], 0, self.screen_width - 1))
        y = float(np.clip(prediction[1], 0, self.screen_height - 1))
        return x, y

    def save(self, path: str | Path) -> None:
        if self.coefficients is None or self.feature_count is None:
            raise RuntimeError("calibration has not been fitted")
        payload = {
            "screen_width": self.screen_width,
            "screen_height": self.screen_height,
            "feature_count": self.feature_count,
            "coefficients": self.coefficients.tolist(),
        }
        destination = Path(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> GazeCalibration:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        calibration = cls(int(payload["screen_width"]), int(payload["screen_height"]))
        coefficients = np.asarray(payload["coefficients"], dtype=float)
        feature_count = int(payload["feature_count"])
        if coefficients.ndim != 2 or coefficients.shape[1] != 2:
            raise ValueError("invalid calibration coefficient shape")
        if coefficients.shape[0] != 1 + feature_count + feature_count * (feature_count + 1) // 2:
            raise ValueError("calibration feature count does not match coefficient shape")
        calibration.coefficients = coefficients
        calibration.feature_count = feature_count
        return calibration


def leave_one_point_out_error(
    features: ArrayLike,
    targets: ArrayLike,
    point_ids: ArrayLike,
    screen_width: int,
    screen_height: int,
) -> float:
    """Return mean pixel error after holding out each calibration target in turn."""
    inputs, outputs, groups = np.asarray(features), np.asarray(targets), np.asarray(point_ids)
    if not (len(inputs) == len(outputs) == len(groups)):
        raise ValueError("features, targets, and point_ids must have the same length")
    errors: list[float] = []
    for point_id in np.unique(groups):
        held_out = groups == point_id
        if np.all(held_out) or np.count_nonzero(~held_out) < 2:
            continue
        mapper = GazeCalibration(screen_width, screen_height)
        mapper.fit(inputs[~held_out], outputs[~held_out])
        predictions = np.asarray([mapper.predict(row) for row in inputs[held_out]])
        errors.extend(np.linalg.norm(predictions - outputs[held_out], axis=1).tolist())
    if not errors:
        raise ValueError("leave-one-point-out evaluation requires at least two target groups")
    return float(np.mean(errors))
