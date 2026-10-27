"""Pure helpers for checking demo prerequisites without opening a camera or GUI."""

from __future__ import annotations

import argparse
import importlib
import os
import shutil
import socket
import stat
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

SOCKET_PATH = Path("/tmp/handsfree-bob.sock")
VOICE_MODULES = ("sounddevice", "faster_whisper", "Quartz", "AppKit", "Foundation")
SOCKET_TIMEOUT_SECONDS = 0.5


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str
    fix: str


def check_python(version: tuple[int, int] | None = None) -> Check:
    actual = version or (sys.version_info.major, sys.version_info.minor)
    return Check(
        "Python 3.12",
        actual == (3, 12),
        f"found {actual[0]}.{actual[1]}",
        "Run `uv python install 3.12` and use `uv run` from the repository.",
    )


def check_file(path: Path, name: str, fix: str) -> Check:
    try:
        passed = path.is_file() and path.stat().st_size > 0
    except OSError as error:
        return Check(name, False, f"cannot inspect {path}: {error}", fix)
    return Check(name, passed, str(path), fix)


def check_calibration(path: Path, screen_size: tuple[int, int] | None) -> Check:
    if not path.is_file():
        return Check(
            "Screen calibration",
            False,
            f"missing {path}",
            "Run `uv run python scripts/spike1_calibrate.py --dry-run` at the demo seat.",
        )
    if screen_size is None:
        return Check(
            "Screen calibration",
            False,
            "could not determine current screen size",
            "Check macOS display access, then rerun this preflight.",
        )
    try:
        from eyecontrol.gaze.calibration import GazeCalibration

        calibration = GazeCalibration.load(path)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return Check(
            "Screen calibration",
            False,
            f"invalid calibration: {error}",
            "Re-run `uv run python scripts/spike1_calibrate.py --dry-run`.",
        )
    matches = (calibration.screen_width, calibration.screen_height) == screen_size
    return Check(
        "Screen calibration",
        matches,
        f"saved {calibration.screen_width}x{calibration.screen_height}; current "
        f"{screen_size[0]}x{screen_size[1]}",
        "Recalibrate at this seat and screen resolution.",
    )


def check_bob(which: str | None = None) -> Check:
    executable = which if which is not None else shutil.which("bob")
    return Check(
        "Bob Shell",
        executable is not None,
        executable or "bob is not on PATH",
        "Install Bob Shell from the official Bob docs, then open a new terminal.",
    )


def check_socket(path: Path = SOCKET_PATH) -> Check:
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        return Check(
            "Daemon socket",
            False,
            f"{path} does not exist",
            "Start the daemon. If a stale path exists, verify its owner and process "
            "before removing it.",
        )
    except OSError as error:
        return Check(
            "Daemon socket",
            False,
            f"cannot inspect {path}: {error}",
            "Check socket permissions and daemon state.",
        )
    if not stat.S_ISSOCK(mode):
        return Check(
            "Daemon socket",
            False,
            f"{path} exists but is not a Unix socket",
            "Inspect the path; do not remove it until you confirm no daemon owns it.",
        )
    if stat.S_IMODE(mode) != 0o600:
        return Check(
            "Daemon socket",
            False,
            f"permissions are {stat.S_IMODE(mode):04o}, expected 0600",
            "Stop the daemon and restart it so it creates a same-user-only socket.",
        )
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(SOCKET_TIMEOUT_SECONDS)
            client.connect(os.fspath(path))
    except (OSError, TimeoutError) as error:
        return Check(
            "Daemon socket",
            False,
            f"socket is not accepting connections: {error}",
            "Check whether the daemon is running; inspect a stale socket before removal.",
        )
    return Check("Daemon socket", True, f"active and mode 0600: {path}", "")


def check_voice_imports(
    importer: Callable[[str], object] = importlib.import_module,
) -> Check:
    try:
        modules = VOICE_MODULES if sys.platform == "darwin" else VOICE_MODULES[:2]
        for module in modules:
            importer(module)
    except (ImportError, OSError) as error:
        return Check(
            "Voice extra",
            False,
            f"could not import voice dependency: {error}",
            "Run `uv sync --locked --all-extras` and resolve any platform dependency errors.",
        )
    names = "sounddevice and faster_whisper"
    if sys.platform == "darwin":
        names += ", Quartz, AppKit, and Foundation"
    return Check("Voice extra", True, f"{names} import", "")


def current_screen_size() -> tuple[int, int] | None:
    try:
        import pyautogui

        size = pyautogui.size()
        return int(size.width), int(size.height)
    except (ImportError, OSError, RuntimeError, KeyError, TypeError):
        return None


def run_checks(
    repo: Path, socket_path: Path = SOCKET_PATH, *, tracking_mode: str = "head"
) -> list[Check]:
    model_path = repo / "models" / "face_landmarker.task"
    calibration_path = repo / "models" / "gaze_calibration.json"
    return [
        check_python(),
        check_file(
            model_path,
            "Face model",
            "Run `uv run python scripts/download_model.py`.",
        ),
        check_calibration(calibration_path, current_screen_size())
        if tracking_mode == "gaze"
        else Check(
            "Head tracking",
            True,
            "No eye calibration required; neutral captured at runtime.",
            "",
        ),
        check_bob(),
        check_socket(socket_path),
        check_voice_imports(),
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="repository root (defaults to the parent of scripts/)",
    )
    parser.add_argument("--socket", type=Path, default=SOCKET_PATH)
    parser.add_argument("--tracking-mode", choices=("head", "gaze"), default="head")
    args = parser.parse_args()
    checks = run_checks(args.repo, args.socket, tracking_mode=args.tracking_mode)
    for check in checks:
        status = "PASS" if check.passed else "FAIL"
        print(f"{status} {check.name}: {check.detail}")
        if not check.passed:
            print(f"  Fix: {check.fix}")
    return 0 if all(check.passed for check in checks) else 1
