"""Collect nine-point gaze calibration, report held-out error, then run live gaze."""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2
import numpy as np
import pyautogui

from eyecontrol.actions.cursor import PyAutoGuiCursor
from eyecontrol.gaze.calibration import (
    CalibrationCollector,
    GazeCalibration,
    leave_one_point_out_error,
    nine_point_targets,
)
from eyecontrol.gaze.features import extract_gaze_features
from eyecontrol.gaze.one_euro import OneEuroFilter
from eyecontrol.tracking.face_landmarker import FaceLandmarker


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run", action="store_true", help="show a gaze dot without moving the cursor"
    )
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--samples-per-point", type=int, default=60)
    parser.add_argument("--discard-frames", type=int, default=5)
    parser.add_argument("--settle-seconds", type=float, default=1.0)
    args = parser.parse_args()
    if not np.isfinite(args.settle_seconds) or args.settle_seconds < 0:
        parser.error("--settle-seconds must be finite and non-negative")

    screen_width, screen_height = pyautogui.size()
    targets = nine_point_targets(screen_width, screen_height)
    collector = CalibrationCollector(args.samples_per_point, args.discard_frames)
    model_path = Path(__file__).resolve().parents[1] / "models" / "face_landmarker.task"
    calibration_path = Path(__file__).resolve().parents[1] / "models" / "gaze_calibration.json"
    camera = cv2.VideoCapture(args.camera)
    if not camera.isOpened():
        raise RuntimeError("Could not open webcam; check macOS Camera permission")

    window = "Hands-Free Bob: Spike 1"
    cv2.namedWindow(window, cv2.WINDOW_NORMAL)
    cv2.setWindowProperty(window, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
    cursor = PyAutoGuiCursor(dry_run=args.dry_run)
    x_filter = OneEuroFilter(min_cutoff=0.7, beta=0.001)
    y_filter = OneEuroFilter(min_cutoff=0.7, beta=0.001)
    try:
        with FaceLandmarker(model_path) as tracker:
            phase = "calibration"
            settle_until = time.monotonic() + args.settle_seconds
            while True:
                ok, frame = camera.read()
                if not ok:
                    raise RuntimeError("Webcam frame read failed")
                frame = cv2.flip(frame, 1)
                timestamp_ms = time.monotonic_ns() // 1_000_000
                result = tracker.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), timestamp_ms)
                canvas = np.zeros((screen_height, screen_width, 3), dtype=np.uint8)
                if phase == "calibration":
                    if collector.complete:
                        samples = collector.samples
                        features = [sample.features for sample in samples]
                        target_rows = [sample.target for sample in samples]
                        point_ids = [sample.point_index for sample in samples]
                        error = leave_one_point_out_error(
                            features, target_rows, point_ids, screen_width, screen_height
                        )
                        calibration = GazeCalibration(screen_width, screen_height)
                        calibration.fit(features, target_rows)
                        calibration.save(calibration_path)
                        print(f"Leave-one-point-out mean error: {error:.1f} pixels")
                        if error > 0.1 * min(screen_width, screen_height):
                            print(
                                "WARNING: calibration error exceeds 10% of the smaller screen "
                                "dimension. Do not rely on small-target clicking; recalibrate "
                                "with steady head position and consistent lighting."
                            )
                        print(f"Calibration saved to {calibration_path}")
                        phase = "live"
                        continue

                    target = targets[collector.point_index]
                    cv2.circle(canvas, (int(target[0]), int(target[1])), 18, (0, 190, 255), -1)
                    cv2.putText(
                        canvas,
                        f"Calibration point {collector.point_index + 1}/9",
                        (30, 55),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        1,
                        (255, 255, 255),
                        2,
                    )
                    if result is not None and time.monotonic() >= settle_until:
                        scores = result.blendshapes
                        eyes_open = (
                            "eyeBlinkLeft" in scores
                            and "eyeBlinkRight" in scores
                            and max(scores["eyeBlinkLeft"], scores["eyeBlinkRight"]) < 0.30
                        )
                        if eyes_open and collector.add_sample(
                            extract_gaze_features(result.landmarks), target
                        ):
                            settle_until = time.monotonic() + args.settle_seconds
                    cv2.imshow(window, canvas)
                elif result is not None:
                    predicted = calibration.predict(extract_gaze_features(result.landmarks))
                    now = time.monotonic()
                    x = x_filter.filter(predicted[0], now)
                    y = y_filter.filter(predicted[1], now)
                    cv2.circle(canvas, (int(x), int(y)), 14, (40, 230, 250), -1)
                    if not args.dry_run:
                        cursor.move_to(int(x), int(y))
                    else:
                        cv2.putText(
                            canvas,
                            f"Dry run: ({x:.0f}, {y:.0f})",
                            (30, 55),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            1,
                            (255, 255, 255),
                            2,
                        )
                    cv2.imshow(window, canvas)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    finally:
        camera.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
