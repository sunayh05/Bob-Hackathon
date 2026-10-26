"""Download Google's MediaPipe Face Landmarker model into the ignored models/ directory."""

from __future__ import annotations

import urllib.request
from pathlib import Path

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/1/face_landmarker.task"
)
ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = ROOT / "models" / "face_landmarker.task"


def main() -> None:
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    if MODEL_PATH.is_file() and MODEL_PATH.stat().st_size > 0:
        print(f"Model already exists: {MODEL_PATH} ({MODEL_PATH.stat().st_size} bytes)")
        return
    temporary_path = MODEL_PATH.with_suffix(".task.part")
    try:
        with urllib.request.urlopen(MODEL_URL, timeout=60) as response:
            if response.status != 200:
                raise RuntimeError(f"model server returned HTTP {response.status}")
            data = response.read()
        if not data:
            raise RuntimeError("model download was empty")
        temporary_path.write_bytes(data)
        temporary_path.replace(MODEL_PATH)
    finally:
        temporary_path.unlink(missing_ok=True)
    print(f"Downloaded {MODEL_PATH} ({MODEL_PATH.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
