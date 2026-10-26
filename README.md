# Hands-Free Bob

Webcam eye-tracking spikes for hands-free Mac cursor control. The implementation is original hackathon code; dependencies are used as libraries, not copied project code.

## Setup

Requires macOS, Python 3.12, and `uv`.

```sh
uv sync
uv run python scripts/download_model.py
```

The Face Landmarker model is downloaded from Google's MediaPipe model storage and is intentionally excluded from version control. Runtime dependencies: [MediaPipe](https://pypi.org/project/mediapipe/), [NumPy](https://pypi.org/project/numpy/), [OpenCV contrib](https://pypi.org/project/opencv-contrib-python/), and [PyAutoGUI](https://pypi.org/project/PyAutoGUI/). Development type checking uses [opencv-stubs](https://pypi.org/project/opencv-stubs/).

## Spikes

```sh
uv run python scripts/spike0_blink_cursor.py --dry-run
uv run python scripts/spike1_calibrate.py --dry-run
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

Remove `--dry-run` to enable cursor injection. Press `q` in the preview window or Ctrl+C in the terminal to stop. Spike 1 displays its calibration targets and gaze dot in a full-screen OpenCV window; run it from a logged-in desktop session.

On first launch, approve Camera access for the terminal or VS Code host in **System Settings > Privacy & Security > Camera**. Live cursor control may also trigger an Accessibility permission prompt; approve the same host under **System Settings > Privacy & Security > Accessibility**, then restart the terminal/VS Code process if macOS requires it. Use dry-run first. Accessibility approval and live camera behavior have not been validated automatically.

See [docs/DESIGN.md](docs/DESIGN.md) for architecture and [docs/CI_PLAN.md](docs/CI_PLAN.md) for the proposed CI scope.
