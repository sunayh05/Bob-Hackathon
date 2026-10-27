from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest

from eyecontrol.daemon.accuracy import AccuracyCheck
from eyecontrol.daemon.runtime import BlinkDiagnostics, handle_voice_key, load_calibration
from eyecontrol.daemon.safety import SafetyHotkey
from eyecontrol.daemon.service import DaemonService
from eyecontrol.gaze.calibration import GazeCalibration


def test_blink_diagnostics_rate_limit_and_report_mode_and_tracking_loss(
    capsys: pytest.CaptureFixture[str],
) -> None:
    diagnostics = BlinkDiagnostics()
    state = {
        "mode": "cursor",
        "blink_state": "eyes open",
        "approval_pending": False,
        "closure_seconds": 0.0,
        "last_closure_seconds": 0.0,
    }
    diagnostics.update(state, (0.1, 0.2), 0)
    assert "L=0.10 R=0.20" in capsys.readouterr().out
    diagnostics.update(state, (0.1, 0.2), 0.1)
    assert capsys.readouterr().out == ""
    state.update(mode="listening", blink_state="very_long_blink", last_closure_seconds=2.0)
    diagnostics.update(state, (0.1, 0.2), 0.2)
    output = capsys.readouterr().out
    assert "mode=listening" in output
    assert "last closure=2.00s" in output
    state["blink_state"] = "no face"
    diagnostics.update(state, None, 1.0)
    output = capsys.readouterr().out
    assert "no eye scores" in output
    assert "frame gap >0.5s reset" in output


def test_voice_key_toggles_listening_without_hardware() -> None:
    service = Mock(spec=DaemonService)
    handle_voice_key(service, True)
    service.toggle_listening.assert_called_once_with()


def test_voice_key_reports_disabled_or_paused(capsys: pytest.CaptureFixture[str]) -> None:
    service = Mock(spec=DaemonService)
    handle_voice_key(service, False)
    service.toggle_listening.assert_not_called()
    assert "restart with --enable-voice" in capsys.readouterr().out
    service.toggle_listening.side_effect = ValueError("daemon is paused")
    handle_voice_key(service, True)
    assert "daemon is paused" in capsys.readouterr().out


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
    now = [0.0]
    safety = SafetyHotkey(lambda: pressed[0], lambda: calls.append("toggle"), clock=lambda: now[0])
    safety.poll()
    pressed[0] = True
    safety.poll()
    safety.poll()
    assert calls == ["toggle"]
    pressed[0] = False
    safety.poll()
    now[0] += 0.2
    safety.poll()
    pressed[0] = True
    safety.poll()
    assert calls == ["toggle", "toggle"]


def test_hotkey_release_noise_does_not_repeat_toggle() -> None:
    pressed, now, calls = [True], [0.0], []
    safety = SafetyHotkey(lambda: pressed[0], lambda: calls.append("toggle"), clock=lambda: now[0])
    safety.poll()
    for index in range(1, 21):
        pressed[0] = index % 2 == 0
        now[0] += 0.03
        safety.poll()
    assert calls == ["toggle"]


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
