from pathlib import Path

import numpy as np
import pytest

from eyecontrol.daemon.accuracy import AccuracyCheck
from eyecontrol.daemon.runtime import load_calibration
from eyecontrol.daemon.safety import SafetyHotkey
from eyecontrol.gaze.calibration import GazeCalibration


def test_calibration_absent_invalid_and_wrong_screen(tmp_path: Path) -> None:
    path = tmp_path / "calibration.json"
    assert load_calibration(path, 1000, 800)[0] is None
    path.write_text("not json")
    assert load_calibration(path, 1000, 800)[0] is None
    calibration = GazeCalibration(1000, 800)
    calibration.fit(np.zeros((2, 6)), [(100, 100), (100, 100)])
    calibration.save(path)
    assert load_calibration(path, 1000, 800)[0] is not None
    assert load_calibration(path, 800, 600)[0] is None


def test_hotkey_once_per_press() -> None:
    pressed = [False]
    calls: list[str] = []
    safety = SafetyHotkey(lambda: pressed[0], lambda: calls.append("toggle"))
    safety.poll()
    pressed[0] = True
    safety.poll()
    safety.poll()
    assert calls == ["toggle"]
    pressed[0] = False
    safety.poll()
    pressed[0] = True
    safety.poll()
    assert calls == ["toggle", "toggle"]


def test_accuracy_known_error_and_hit(tmp_path: Path) -> None:
    check = AccuracyCheck(1000, 800, count=1)
    target = check.target
    check.update(None, 0)
    for index in range(20):
        check.update((target[0] + 30, target[1] + 40), 1 + index / 10)
    check.update(None, 4)
    assert check.complete
    assert check.results[0].mean_error == pytest.approx(50)
    assert check.results[0].hit
    path = tmp_path / "ACCURACY.md"
    check.write(path, "synthetic test only")
    assert "50.0 px" in path.read_text()
    assert "100.0%" in path.read_text()


def test_accuracy_missing_tracking_is_not_zero_error(tmp_path: Path) -> None:
    check = AccuracyCheck(1000, 800, count=1)
    with pytest.raises(ValueError, match="incomplete"):
        check.write(tmp_path / "no-report.md", "test")
    check.update(None, 0)
    check.update(None, 4)
    assert check.results[0].mean_error is None
    assert not check.results[0].hit


def test_accuracy_requires_sustained_hit_not_one_lucky_sample() -> None:
    check = AccuracyCheck(1000, 800, count=1)
    check.update(None, 0)
    check.update(check.target, 1)
    check.update(None, 1.1)
    check.update(check.target, 2)
    check.update(None, 4)
    assert not check.results[0].hit
