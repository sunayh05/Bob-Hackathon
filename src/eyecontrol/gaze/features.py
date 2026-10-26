"""Convert Face Landmarker normalized points into a compact gaze feature vector."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np


def extract_gaze_features(landmarks: Sequence[Sequence[float]]) -> np.ndarray:
    """Return left/right iris ratios and nose position for regression.

    Iris centers (468 and 473) are projected between each eye's corner landmarks;
    adding normalized nose position gives the polynomial mapper a simple head-pose
    cue without depending on camera pixels or facial transformation matrices.
    """
    if len(landmarks) < 478:
        raise ValueError("Face Landmarker output must include 478 iris landmarks")

    points = np.asarray(landmarks, dtype=float)

    def eye_ratio(iris: int, corner_a: int, corner_b: int) -> tuple[float, float]:
        first, second, center = points[corner_a, :2], points[corner_b, :2], points[iris, :2]
        horizontal = second - first
        width_squared = float(np.dot(horizontal, horizontal))
        if width_squared <= 1e-12:
            raise ValueError("eye corner landmarks are coincident")
        ratio_x = float(np.dot(center - first, horizontal) / width_squared)
        midpoint = (first + second) / 2.0
        vertical_scale = max(float(np.linalg.norm(horizontal)), 1e-6)
        ratio_y = float((center[1] - midpoint[1]) / vertical_scale)
        return ratio_x, ratio_y

    # 33/133 and 362/263 are the eye corners; 468/473 are iris centers.
    right_eye = eye_ratio(468, 33, 133)
    left_eye = eye_ratio(473, 362, 263)
    nose = points[1, :2]
    return np.asarray((*left_eye, *right_eye, float(nose[0]), float(nose[1])), dtype=float)
