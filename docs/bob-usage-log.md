# Bob Usage Log

## Spike 0 and Spike 1

- **Requirements and design:** Used `docs/DESIGN.md` as the architecture and gesture reference; kept this implementation to tracking, cursor control, blink detection, calibration, smoothing, and the requested CI proposal.
- **Implementation:** Added original project scaffolding, tracking and gaze modules, the cursor adapter, calibration and demo scripts, and camera-free tests. No existing eye-tracking project code was copied.
- **Testing:** Added synthetic blink sequences, One Euro filter cases, and known-mapping/JSON calibration tests; all 10 tests pass locally.
- **Review and risk:** Checked the current MediaPipe Tasks API and model URL, inspected the resolved OpenCV dependency tree, and ran model-backed tracker construction with a synthetic blank frame. Live camera, gaze accuracy, and macOS privacy permissions remain unverified.
- **Documentation:** Added setup and manual permission steps to `README.md`, the proposed CI scope to `docs/CI_PLAN.md`, and findings to `docs/DESIGN.md`.

## 2026-10-26: Validation and OpenCV Repair

### Initial validation

The implementation session ran `uv sync`, `uv run ruff check .`,
`uv run ruff format --check .`, `uv run pytest`, and `uv run pyright` successfully.
Results: 19 Python files formatted, 10 tests passed, and zero Pyright errors or
warnings. These checks were not rerun during the subsequent environment repair.

`uv run python scripts/download_model.py` downloaded the 3,758,596-byte model.
The tracker constructed successfully and processed a synthetic blank RGB frame,
returning `None` (no detected face). This did not exercise OpenCV or pyautogui.

### Failure and cause

The user's Spike 0 dry-run failed while importing pyautogui through pyscreeze:
`AttributeError: module 'cv2' has no attribute '__version__'`.
Diagnosis confirmed `cv2.__file__` was `None`, `cv2.__version__` was missing,
and `cv2.VideoCapture` was absent.

The initial environment contained both `opencv-python` and
`opencv-contrib-python`, which install overlapping `cv2` files. The direct
dependency was changed to contrib only, but uninstalling the other wheel deleted
shared runtime files. Package metadata still reported contrib as installed.
The earlier interpretation that this was merely missing type information was
incorrect: adding `opencv-stubs` allowed static checking but did not repair the
runtime. The initial validation report therefore overstated OpenCV readiness.

### Repair and verified results

Ran from the repository root:

```sh
uv sync --reinstall-package opencv-contrib-python
uv run python -c 'import cv2; import numpy as np; import pyautogui; print("OpenCV:", cv2.__version__); print("Module:", cv2.__file__); print("VideoCapture available:", callable(cv2.VideoCapture)); frame = cv2.cvtColor(np.zeros((16, 16, 3), dtype=np.uint8), cv2.COLOR_BGR2RGB); print("Synthetic color conversion:", frame.shape); print("pyautogui import: PASS")'
uv run python scripts/spike0_blink_cursor.py --help
uv run python scripts/spike1_calibrate.py --help
```

All commands exited successfully. OpenCV reported `5.0.0`, its module resolved
to the installed `cv2/__init__.py`, `VideoCapture` was callable, synthetic color
conversion returned shape `(16, 16, 3)`, and pyautogui imported successfully.
Both scripts displayed their CLI help without opening the camera.

The repair changed only the local virtual environment, not application code or
dependency declarations. Keep only `opencv-contrib-python` as the OpenCV runtime
distribution; do not install the overlapping `opencv-python` wheel alongside it.

### Remaining verification

Camera capture, GUI rendering, cursor injection, macOS privacy permissions, and
real gaze accuracy remain unverified in this work log. Import checks and synthetic
tests do not establish live usability. From the repository root, the human can
run each script with `--dry-run` before testing input injection. No commit, push,
or GitHub Actions workflow was created.
