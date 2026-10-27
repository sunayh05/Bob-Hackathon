"""Synchronous MediaPipe Face Landmarker wrapper for webcam video frames."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import mediapipe as mp
import numpy as np

from eyecontrol.actions.head_pointer import rotation_angles


@dataclass(frozen=True)
class TrackingResult:
    """Landmarks and blendshape scores for the first detected face, if any."""

    landmarks: tuple[tuple[float, float, float], ...]
    blendshapes: dict[str, float]
    head_rotation: tuple[float, float] | None = None


class FaceLandmarker:
    """Own a MediaPipe Tasks video landmarker and convert RGB frames to plain data."""

    def __init__(self, model_path: str | Path) -> None:
        model = Path(model_path)
        if not model.is_file():
            raise FileNotFoundError(f"Face Landmarker model not found: {model}")

        options = mp.tasks.vision.FaceLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(model)),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            num_faces=1,
            output_face_blendshapes=True,
            output_facial_transformation_matrixes=True,
        )
        self._landmarker = mp.tasks.vision.FaceLandmarker.create_from_options(options)

    def process(self, rgb_frame: np.ndarray, timestamp_ms: int) -> TrackingResult | None:
        """Process one uint8 RGB frame; timestamps must increase between calls."""
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb_frame))
        result = self._landmarker.detect_for_video(image, timestamp_ms)
        if not result.face_landmarks:
            return None

        landmarks = tuple(
            (float(point.x), float(point.y), float(point.z)) for point in result.face_landmarks[0]
        )
        blendshapes = {
            category.category_name: float(category.score)
            for category in (result.face_blendshapes[0] if result.face_blendshapes else ())
        }
        transforms = result.facial_transformation_matrixes
        # Input frames are already mirrored; a second yaw reversal inverts steering.
        pose = rotation_angles(transforms[0]) if len(transforms) else None
        return TrackingResult(landmarks=landmarks, blendshapes=blendshapes, head_rotation=pose)

    def close(self) -> None:
        self._landmarker.close()

    def __enter__(self) -> FaceLandmarker:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
