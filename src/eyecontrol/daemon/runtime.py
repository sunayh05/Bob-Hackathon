"""macOS main-thread camera/GUI runner; imports hardware libraries only at startup."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from threading import current_thread, main_thread
from time import monotonic, monotonic_ns
from typing import Any, cast

import numpy as np

from eyecontrol.actions.blink import BlinkThresholds
from eyecontrol.actions.cursor import PyAutoGuiCursor
from eyecontrol.daemon.accuracy import AccuracyCheck
from eyecontrol.daemon.core import DaemonCore
from eyecontrol.daemon.motion import MotionConfig
from eyecontrol.daemon.safety import SafetyHotkey
from eyecontrol.daemon.service import DaemonService
from eyecontrol.daemon.socket_server import SocketServer
from eyecontrol.gaze.calibration import GazeCalibration
from eyecontrol.gaze.features import extract_gaze_features

ROOT = Path(__file__).resolve().parents[3]


def load_calibration(path: Path, width: int, height: int) -> tuple[GazeCalibration | None, str]:
    try:
        calibration = GazeCalibration.load(path)
        if (calibration.screen_width, calibration.screen_height) != (width, height):
            raise ValueError("calibration screen size differs from the primary display")
        if calibration.feature_count != 6 or calibration.coefficients is None:
            raise ValueError("calibration must contain six-feature coefficients")
        if not np.isfinite(calibration.coefficients).all():
            raise ValueError("calibration contains non-finite coefficients")
        return calibration, "Calibration loaded"
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as error:
        return None, f"Gaze control disabled: cannot load calibration {path}: {error}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--socket", default="/tmp/handsfree-bob.sock")
    parser.add_argument("--calibration", type=Path, default=ROOT / "models/gaze_calibration.json")
    parser.add_argument("--model", type=Path, default=ROOT / "models/face_landmarker.task")
    parser.add_argument("--dwell-seconds", type=float, default=1.0)
    parser.add_argument("--dwell-radius", type=float, default=35.0)
    parser.add_argument("--freeze-score", type=float, default=0.45)
    parser.add_argument("--pre-blink-seconds", type=float, default=0.08)
    parser.add_argument("--recovery-seconds", type=float, default=0.15)
    parser.add_argument("--dead-zone", type=float, default=8.0)
    parser.add_argument("--edge-margin", type=float, default=0.0)
    parser.add_argument("--snap-radius", type=float, default=0.0)
    parser.add_argument("--snap-target", type=float, nargs=2, action="append", default=[])
    parser.add_argument("--min-cutoff", type=float, default=1.0)
    parser.add_argument("--beta", type=float, default=0.01)
    parser.add_argument("--blink-close-score", type=float, default=0.65)
    parser.add_argument("--blink-open-score", type=float, default=0.40)
    parser.add_argument("--long-blink-seconds", type=float, default=0.45)
    parser.add_argument("--very-long-blink-seconds", type=float, default=1.5)
    parser.add_argument("--pause-seconds", type=float, default=3.0)
    parser.add_argument("--accuracy-targets", type=int, default=0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--accuracy-report", type=Path, default=ROOT / "docs/ACCURACY.md")
    args = parser.parse_args()
    if current_thread() is not main_thread():
        raise RuntimeError("Camera and OpenCV GUI must run on the main thread")
    if args.accuracy_targets < 0:
        parser.error("--accuracy-targets must be non-negative")

    import cv2
    import pyautogui
    import Quartz

    from eyecontrol.tracking.face_landmarker import FaceLandmarker

    width, height = pyautogui.size()
    calibration, status = load_calibration(args.calibration, width, height)
    print(status)
    if args.accuracy_targets and calibration is None:
        parser.error("accuracy check requires a valid calibration; run spike1_calibrate.py first")
    motion = MotionConfig(
        freeze_score=args.freeze_score,
        pre_blink_seconds=args.pre_blink_seconds,
        recovery_seconds=args.recovery_seconds,
        dead_zone=args.dead_zone,
        min_cutoff=args.min_cutoff,
        beta=args.beta,
        edge_margin=args.edge_margin,
        snap_radius=args.snap_radius,
        targets=tuple(tuple(point) for point in args.snap_target),
    )
    blink = BlinkThresholds(
        close_score=args.blink_close_score,
        open_score=args.blink_open_score,
        long_blink_seconds=args.long_blink_seconds,
        very_long_blink_seconds=args.very_long_blink_seconds,
        pause_seconds=args.pause_seconds,
    )
    core = DaemonCore(
        width,
        height,
        calibrated=calibration is not None,
        motion=motion,
        blink=blink,
        dwell_seconds=args.dwell_seconds,
        dwell_radius=args.dwell_radius,
    )
    dry_run = args.dry_run or bool(args.accuracy_targets)
    service = DaemonService(core, PyAutoGuiCursor(dry_run=dry_run))
    quartz: Any = Quartz
    key_state = quartz.CGEventSourceKeyState
    session_state = quartz.kCGEventSourceStateCombinedSessionState

    def pause_on_hotkey_error() -> None:
        print("Global hotkey reader failed; daemon paused. Check Input Monitoring permission.")
        service.request("pause", {})

    safety = SafetyHotkey(
        lambda: bool(key_state(session_state, 100)), service.toggle_pause, pause_on_hotkey_error
    )
    accuracy = (
        AccuracyCheck(width, height, args.accuracy_targets, args.seed)
        if args.accuracy_targets
        else None
    )
    print("F8 (or Fn+F8): global pause/resume; P in preview: pause/resume; Q/Esc or Ctrl+C: exit")
    print("Hold both eyes closed for 3 s to pause. VoiceController is a no-op stub.")
    print(f"Blink settings: {asdict(blink)}; motion settings: {asdict(motion)}")
    camera = None
    window = "Hands-Free Bob"
    service.start()
    try:
        with SocketServer(service, args.socket), FaceLandmarker(args.model) as tracker:
            safety.start()
            camera = cv2.VideoCapture(args.camera)
            if not camera.isOpened():
                raise RuntimeError(
                    "Webcam unavailable; check macOS Camera permission for the launcher"
                )
            cv2.namedWindow(window, cv2.WINDOW_NORMAL)
            if accuracy:
                cv2.setWindowProperty(window, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
            while True:
                ok, frame = camera.read()
                if not ok:
                    service.request("pause", {})
                    raise RuntimeError("Webcam frame read failed; daemon paused")
                frame = cv2.flip(frame, 1)
                result = tracker.process(
                    cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), monotonic_ns() // 1_000_000
                )
                now = monotonic()
                gaze = None
                scores = None
                if result is not None:
                    blendshapes = result.blendshapes
                    if "eyeBlinkLeft" in blendshapes and "eyeBlinkRight" in blendshapes:
                        scores = (blendshapes["eyeBlinkRight"], blendshapes["eyeBlinkLeft"])
                    if calibration is not None:
                        try:
                            gaze = calibration.predict(extract_gaze_features(result.landmarks))
                        except (ValueError, RuntimeError):
                            gaze = None
                service.frame(gaze, scores, now)
                state = service.snapshot()
                if accuracy:
                    sample = (
                        tuple(state["gaze"])
                        if state["gaze"] is not None and not state["frozen"]
                        else None
                    )
                    accuracy.update(sample, now)
                    if accuracy.complete:
                        accuracy.write(args.accuracy_report, json.dumps(asdict(motion)))
                        print(f"Accuracy results written to {args.accuracy_report}")
                        break
                    canvas = np.zeros((height, width, 3), dtype=np.uint8)
                    target = (round(accuracy.target[0]), round(accuracy.target[1]))
                    cv2.circle(canvas, target, 120, (80, 80, 80), 1)
                    cv2.circle(canvas, target, 12, (0, 190, 255), -1)
                    if sample:
                        cv2.circle(
                            canvas, tuple(round(value) for value in sample), 8, (80, 230, 100), -1
                        )
                else:
                    canvas = frame
                label = (
                    f"{state['mode']} | {state['blink_state']} | "
                    f"dwell {state['dwell_progress']:.0%}"
                )
                cv2.putText(
                    canvas, label, (16, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1
                )
                if scores:
                    cv2.putText(
                        canvas,
                        f"L {scores[0]:.2f} R {scores[1]:.2f} | frozen {state['frozen']}",
                        (16, 55),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.6,
                        (255, 255, 255),
                        1,
                    )
                if state["paused"] or not state["calibrated"]:
                    banner = "PAUSED" if state["paused"] else "NO CALIBRATION - GAZE DISABLED"
                    cv2.putText(
                        canvas, banner, (16, 85), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 80, 255), 2
                    )
                if state["last_error"]:
                    cv2.putText(
                        canvas,
                        "Backend error; see terminal",
                        (16, 110),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.6,
                        (0, 80, 255),
                        1,
                    )
                    print(state["last_error"])
                cv2.ellipse(
                    cast(Any, canvas),
                    (canvas.shape[1] - 45, 45),
                    (22, 22),
                    -90,
                    0,
                    360 * state["dwell_progress"],
                    (80, 230, 100),
                    3,
                )
                cv2.imshow(window, canvas)
                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), 27):
                    break
                if key == ord("p"):
                    service.toggle_pause()
                if cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1:
                    break
    except KeyboardInterrupt:
        print("Stopped by Ctrl+C")
    finally:
        safety.close()
        service.close()
        if camera is not None:
            camera.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
