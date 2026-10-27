from __future__ import annotations

import socket
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

import eyecontrol.preflight as preflight
from eyecontrol.gaze.calibration import GazeCalibration
from eyecontrol.preflight import (
    check_bob,
    check_calibration,
    check_file,
    check_python,
    check_socket,
    check_voice_imports,
)


def test_python_check_requires_312() -> None:
    assert check_python((3, 12)).passed
    assert not check_python((3, 11)).passed


def test_asset_check_reports_missing_and_present(tmp_path: Path) -> None:
    asset = tmp_path / "face_landmarker.task"
    assert not check_file(asset, "Face model", "download").passed
    asset.write_bytes(b"model")
    assert check_file(asset, "Face model", "download").passed


def test_calibration_check_matches_screen_dimensions(tmp_path: Path) -> None:
    path = tmp_path / "gaze_calibration.json"
    calibration = GazeCalibration(1920, 1080)
    calibration.fit([[0.0], [1.0]], [[0.0, 0.0], [1919.0, 1079.0]])
    calibration.save(path)

    assert check_calibration(path, (1920, 1080)).passed
    assert not check_calibration(path, (1440, 900)).passed
    assert not check_calibration(tmp_path / "missing.json", (1920, 1080)).passed


def test_bob_check_reports_path_state(monkeypatch: pytest.MonkeyPatch) -> None:
    assert check_bob("/usr/local/bin/bob").passed
    monkeypatch.setattr(preflight.shutil, "which", lambda _: None)
    assert not check_bob().passed


def test_socket_check_requires_active_private_unix_socket(tmp_path: Path) -> None:
    path = tmp_path / "daemon.sock"
    assert not check_socket(path).passed
    with TemporaryDirectory(prefix="hf-", dir="/tmp") as directory:
        path = Path(directory) / "daemon.sock"
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            listener.bind(str(path))
            path.chmod(0o600)
            listener.listen()
            assert check_socket(path).passed
        finally:
            listener.close()


def test_voice_check_reports_import_failure() -> None:
    def missing_import(module: str) -> object:
        raise ImportError(f"{module} unavailable")

    assert not check_voice_imports(missing_import).passed
    assert check_voice_imports(lambda _: object()).passed


def test_head_preflight_never_loads_eye_calibration(tmp_path, monkeypatch) -> None:
    def forbidden(*args):
        raise AssertionError("head mode must not check eye calibration or screen size")

    monkeypatch.setattr(preflight, "check_calibration", forbidden)
    monkeypatch.setattr(preflight, "current_screen_size", forbidden)
    monkeypatch.setattr(
        preflight, "check_voice_imports", lambda: preflight.Check("Voice", True, "", "")
    )
    checks = preflight.run_checks(tmp_path)
    assert any(check.name == "Head tracking" and check.passed for check in checks)
