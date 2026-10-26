"""macOS main-thread camera/GUI runner; imports hardware libraries only at startup."""

import argparse
import json
from contextlib import nullcontext
from dataclasses import asdict
from pathlib import Path
from threading import current_thread, main_thread
from time import monotonic, monotonic_ns
from typing import Any, cast

import numpy as np

from eyecontrol.actions.blink import BlinkThresholds
from eyecontrol.actions.cursor import PyAutoGuiCursor
from eyecontrol.daemon.accuracy import AccuracyCheck
from eyecontrol.daemon.activity import TaskActivity
from eyecontrol.daemon.core import DaemonCore
from eyecontrol.daemon.dashboard import DashboardServer
from eyecontrol.daemon.motion import MotionConfig
from eyecontrol.daemon.safety import SafetyHotkey
from eyecontrol.daemon.service import DaemonService
from eyecontrol.daemon.socket_server import SocketServer
from eyecontrol.gaze.calibration import GazeCalibration
from eyecontrol.gaze.features import extract_gaze_features

ROOT = Path(__file__).resolve().parents[3]


class BlinkDiagnostics:
    """Rate-limit score samples while reporting gestures and mode changes immediately."""

    def __init__(self) -> None:
        self._next_sample = 0.0
        self._previous: tuple[object, ...] | None = None
        self._last_frame: float | None = None

    def update(self, state: dict[str, Any], scores: tuple[float, float] | None, now: float) -> None:
        gap = self._last_frame is not None and now - self._last_frame > 0.5
        self._last_frame = now
        status = (state["mode"], state["blink_state"], state["approval_pending"])
        if now < self._next_sample and status == self._previous and not gap:
            return
        self._next_sample = now + 0.5
        self._previous = status
        levels = "no eye scores" if scores is None else f"L={scores[0]:.2f} R={scores[1]:.2f}"
        print(
            f"Blink: {levels}; closed={state['closure_seconds']:.2f}s; "
            f"last closure={state['last_closure_seconds']:.2f}s; "
            f"detected={state['blink_state']}; mode={state['mode']}; "
            f"approval={state['approval_pending']}"
            + ("; frame gap >0.5s reset the gesture" if gap else ""),
            flush=True,
        )


def handle_voice_key(service: DaemonService, enabled: bool) -> None:
    if not enabled:
        print("Voice is disabled; restart with --enable-voice.", flush=True)
        return
    try:
        service.toggle_listening()
    except ValueError as error:
        print(f"Voice: {error}", flush=True)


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
    parser.add_argument("--dead-zone", type=float, default=18.0)
    parser.add_argument("--median-window", type=int, default=5)
    parser.add_argument("--edge-margin", type=float, default=0.0)
    parser.add_argument("--snap-radius", type=float, default=0.0)
    parser.add_argument("--snap-target", type=float, nargs=2, action="append", default=[])
    parser.add_argument("--min-cutoff", type=float, default=0.7)
    parser.add_argument("--beta", type=float, default=0.001)
    parser.add_argument("--blink-close-score", type=float, default=BlinkThresholds().close_score)
    parser.add_argument("--blink-open-score", type=float, default=BlinkThresholds().open_score)
    parser.add_argument("--long-blink-seconds", type=float, default=0.45)
    parser.add_argument("--very-long-blink-seconds", type=float, default=1.5)
    parser.add_argument("--pause-seconds", type=float, default=3.0)
    parser.add_argument("--accuracy-targets", type=int, default=0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--accuracy-report", type=Path, default=ROOT / "docs/ACCURACY.md")
    parser.add_argument("--enable-voice", action="store_true", help="enable local voice commands")
    parser.add_argument("--dashboard", action="store_true", help="serve the local browser task UI")
    parser.add_argument("--dashboard-port", type=int, default=8765)
    parser.add_argument("--audio-device", help="sounddevice microphone name")
    parser.add_argument(
        "--debug-blink",
        action="store_true",
        help="print eye scores, blink durations and mode changes",
    )
    parser.add_argument(
        "--debug-voice",
        action="store_true",
        help="print recognized transcripts to the terminal (may contain private text)",
    )
    args = parser.parse_args()
    blink_diagnostics = BlinkDiagnostics() if args.debug_blink else None
    if current_thread() is not main_thread():
        raise RuntimeError("Camera and OpenCV GUI must run on the main thread")
    if args.accuracy_targets < 0:
        parser.error("--accuracy-targets must be non-negative")
    if args.debug_voice and not args.enable_voice:
        parser.error("--debug-voice requires --enable-voice")
    if not 0 <= args.dashboard_port <= 65535:
        parser.error("--dashboard-port must be between 0 and 65535")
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
        median_window=args.median_window,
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
    voice = None
    activity = TaskActivity()
    if args.enable_voice:
        from eyecontrol.voice.audio import SoundDeviceAudioSource
        from eyecontrol.voice.bob import BobCommandRunner, BobVoiceController
        from eyecontrol.voice.stt import FasterWhisperTranscriber
        from eyecontrol.voice.typing import TextTyper

        voice = BobVoiceController(
            audio=SoundDeviceAudioSource(
                device=args.audio_device,
                on_status=(
                    (lambda message: print(f"Voice: {message}", flush=True))
                    if args.debug_voice
                    else None
                ),
            ),
            transcriber=FasterWhisperTranscriber(),
            typer=TextTyper(),
            runner=BobCommandRunner(ROOT, activity=activity),
            debug_transcripts=args.debug_voice,
            activity=activity,
        )
    service = DaemonService(core, PyAutoGuiCursor(dry_run=dry_run), voice=voice, activity=activity)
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
    print("Hold both eyes closed for 3 s to pause.")
    if args.enable_voice:
        print(
            "Voice ready, not recording. In the camera window, V starts/stops recording; "
            "or close both eyes for 1.5 to under 3 seconds, then reopen."
        )
        print(
            "Speak only while LISTENING. Stop recording to transcribe, then use a "
            "0.45-to-under-3-second blink to approve a pending Bob command."
        )
    else:
        print("Voice disabled; pass --enable-voice to enable microphone and Bob commands.")
    print(f"Blink settings: {asdict(blink)}; motion settings: {asdict(motion)}")
    camera = None
    window = "Hands-Free Bob"
    service.start()
    try:
        with (
            SocketServer(service, args.socket),
            DashboardServer(service, activity, args.dashboard_port, voice_enabled=args.enable_voice)
            if args.dashboard
            else nullcontext(),
            FaceLandmarker(args.model) as tracker,
        ):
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
                if blink_diagnostics is not None:
                    blink_diagnostics.update(state, scores, now)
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
                if args.enable_voice:
                    voice_hint = (
                        "LISTENING: speak, then press V / long blink to submit"
                        if state["mode"] == "listening"
                        else "Voice: V / 1.5-3s blink to start; reopen eyes"
                    )
                    if state["paused"]:
                        voice_hint = "Voice paused: F8 or P to resume"
                    elif state["approval_pending"]:
                        voice_hint = "APPROVE BOB: close eyes 0.45-3s, reopen; hold 3s to cancel"
                    cv2.putText(
                        canvas,
                        voice_hint,
                        (16, canvas.shape[0] - 20),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.5,
                        (0, 230, 255),
                        1,
                    )
                if scores:
                    cv2.putText(
                        canvas,
                        f"L {scores[0]:.2f} R {scores[1]:.2f} | "
                        f"closed {state['closure_seconds']:.1f}s | frozen {state['frozen']}",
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
                if key in (ord("v"), ord("V")):
                    print("Voice: V received in camera preview.", flush=True)
                    handle_voice_key(service, args.enable_voice)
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
