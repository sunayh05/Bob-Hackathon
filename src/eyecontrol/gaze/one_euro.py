"""A scalar One Euro filter suitable for independently filtering gaze axes."""

from __future__ import annotations

import math


class OneEuroFilter:
    """Low-pass values with speed-adaptive cutoff and monotonic timestamps."""

    def __init__(
        self,
        min_cutoff: float = 1.0,
        beta: float = 0.0,
        derivative_cutoff: float = 1.0,
    ) -> None:
        if min_cutoff <= 0 or derivative_cutoff <= 0 or beta < 0:
            raise ValueError("cutoffs must be positive and beta must be non-negative")
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.derivative_cutoff = derivative_cutoff
        self._value: float | None = None
        self._derivative = 0.0
        self._timestamp: float | None = None

    @staticmethod
    def _alpha(cutoff: float, elapsed: float) -> float:
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / elapsed)

    def filter(self, value: float, timestamp: float) -> float:
        if self._timestamp is None:
            self._timestamp = timestamp
            self._value = value
            return value
        elapsed = timestamp - self._timestamp
        if elapsed <= 0:
            raise ValueError("timestamps must increase")

        previous = self._value
        assert previous is not None
        raw_derivative = (value - previous) / elapsed
        derivative_alpha = self._alpha(self.derivative_cutoff, elapsed)
        self._derivative += derivative_alpha * (raw_derivative - self._derivative)
        cutoff = self.min_cutoff + self.beta * abs(self._derivative)
        value_alpha = self._alpha(cutoff, elapsed)
        self._value = previous + value_alpha * (value - previous)
        self._timestamp = timestamp
        return self._value
