"""Preview face tracking and blink gestures; press q or Ctrl+C to stop."""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2
import pyautogui

from eyecontrol.actions.blink import BlinkDetector, Gesture
from eyecontrol.actions.cursor import PyAutoGuiCursor
from eyecontrol.tracking.face_landmarker import FaceLandmarker


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run", action="store_true", help="log input actions without injecting"
    )
    parser.add_argument("--camera", type=int, default=0)
    args = parser.parse_args()

    model_path = Path(__file__).resolve().parents[1] / "models" / "face_landmarker.task"
    camera = cv2.VideoCapture(args.camera)
    if not camera.isOpened():
        raise RuntimeError("Could not open webcam; check macOS Camera permission")

    cursor = PyAutoGuiCursor(dry_run=args.dry_run)
    detector = BlinkDetector()
    cv2.namedWindow("Hands-Free Bob: Spike 0", cv2.WINDOW_NORMAL)
    try:
        with FaceLandmarker(model_path) as tracker:
            while True:
                ok, frame = camera.read()
                if not ok:
                    raise RuntimeError("Webcam frame read failed")
                frame = cv2.flip(frame, 1)
                height, width = frame.shape[:2]
                result = tracker.process(
                    cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), time.monotonic_ns() // 1_000_000
                )
                label = "No face"
                if result:
                    for x, y, _ in result.landmarks:
                        cv2.circle(frame, (int(x * width), int(y * height)), 1, (80, 220, 100), -1)
                    scores = result.blendshapes
                    events = detector.update(
                        scores.get("eyeBlinkLeft", 0.0),
                        scores.get("eyeBlinkRight", 0.0),
                        time.monotonic(),
                    )
                    nose_x, nose_y, _ = result.landmarks[1]
                    screen_width, screen_height = pyautogui.size()
                    cursor.move_to(int(nose_x * screen_width), int(nose_y * screen_height))
                    label = (
                        f"Tracking | blink L {scores.get('eyeBlinkLeft', 0):.2f} "
                        f"R {scores.get('eyeBlinkRight', 0):.2f}"
                    )
                    for event in events:
                        print(f"Gesture: {event.value}")
                        if event is Gesture.LONG_BLINK:
                            cursor.click()
                cv2.putText(
                    frame, label, (16, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (40, 230, 250), 2
                )
                cv2.putText(
                    frame,
                    "q: quit | Ctrl+C: emergency stop",
                    (16, height - 18),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    (255, 255, 255),
                    1,
                )
                cv2.imshow("Hands-Free Bob: Spike 0", frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    finally:
        camera.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
