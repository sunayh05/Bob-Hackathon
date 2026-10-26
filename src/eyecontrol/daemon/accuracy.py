"""Timed random-target accuracy protocol and auditable Markdown measurements."""

from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from math import dist
from pathlib import Path
from random import Random

from eyecontrol.daemon.motion import Point


@dataclass(frozen=True)
class TargetResult:
    target: Point
    samples: int
    mean_error: float | None
    hit: bool


class AccuracyCheck:
    """One-second settling plus three seconds measured per target.

    A hit requires continuous gaze within 120 px for 400 ms (gaps >200 ms break
    continuity). Missing tracking counts as a missed target, never a zero error.
    Mean error weights each sampled target equally; per-target coverage is saved.
    """

    def __init__(self, width: int, height: int, count: int = 9, seed: int = 42) -> None:
        if count < 1 or width < 1 or height < 1:
            raise ValueError("positive target count and screen size required")
        self.width, self.height, self.seed = width, height, seed
        generator = Random(seed)
        self.targets = tuple(
            (generator.uniform(0.1, 0.9) * (width - 1), generator.uniform(0.1, 0.9) * (height - 1))
            for _ in range(count)
        )
        self.results: list[TargetResult] = []
        self.started: float | None = None
        self._errors: list[float] = []
        self._inside_since: float | None = None
        self._last_sample: float | None = None
        self._hit = False

    @property
    def complete(self) -> bool:
        return len(self.results) == len(self.targets)

    @property
    def target(self) -> Point:
        return self.targets[min(len(self.results), len(self.targets) - 1)]

    def update(self, gaze: Point | None, now: float) -> None:
        if self.complete:
            return
        if self.started is None:
            self.started = now
            return
        elapsed = now - self.started
        if elapsed >= 4:
            self.results.append(
                TargetResult(
                    self.target,
                    len(self._errors),
                    sum(self._errors) / len(self._errors) if self._errors else None,
                    self._hit,
                )
            )
            self.started = None
            self._errors = []
            self._inside_since = self._last_sample = None
            self._hit = False
            return
        if elapsed < 1:
            return
        if gaze is None:
            self._inside_since = self._last_sample = None
            return
        error = dist(self.target, gaze)
        self._errors.append(error)
        if error > 120:
            self._inside_since = None
        else:
            if self._last_sample is None or now - self._last_sample > 0.2:
                self._inside_since = None
            if self._inside_since is None:
                self._inside_since = now
            if now - self._inside_since >= 0.4:
                self._hit = True
        self._last_sample = now

    def write(self, path: Path, settings: str) -> None:
        if not self.complete:
            raise ValueError("incomplete accuracy run; no measurements written")
        errors = [result.mean_error for result in self.results if result.mean_error is not None]
        mean = f"{sum(errors) / len(errors):.1f} px" if errors else "not measured (no valid gaze)"
        hit_rate = 100 * sum(result.hit for result in self.results) / len(self.targets)
        rows = [
            f"\n## Run {datetime.now(UTC).isoformat()}\n",
            f"Screen: {self.width}x{self.height} logical pixels; seed: {self.seed}.\n",
            "Protocol: 1 s settle + 3 s sampling per target; hit = within 120 px for 400 ms.\n",
            f"Mean per-target pixel error: **{mean}** "
            f"({len(errors)}/{len(self.targets)} targets sampled).\n",
            f"Targets hit: **{hit_rate:.1f}%**; targets without gaze count as misses.\n",
            "Measurement uses the daemon's smoothed gaze; frozen frames are excluded.\n",
            f"Settings: `{settings}`\n",
            "| Target | Position | Samples | Mean error (px) | Hit |",
            "|---|---|---|---|---|",
        ]
        for index, result in enumerate(self.results, 1):
            error = f"{result.mean_error:.1f}" if result.mean_error is not None else "not measured"
            rows.append(
                f"| {index} | {result.target[0]:.0f}, {result.target[1]:.0f} "
                f"| {result.samples} | {error} | {result.hit} |"
            )
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as output:
            output.write("\n".join(rows) + "\n")

    def measurements(self) -> list[dict[str, object]]:
        return [asdict(result) for result in self.results]
