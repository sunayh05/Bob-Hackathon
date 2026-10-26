# CI Plan

## First iteration

Run three independent GitHub Actions jobs on pushes and pull requests:

- **Lint and format:** install the project with `uv sync`, then run `uv run ruff check .` and `uv run ruff format --check .`.
- **Type check:** run `uv run pyright` against `src/` and `scripts/`.
- **Tests:** run `uv run pytest`; tests use synthetic blendshape sequences and NumPy arrays only.

Use `astral-sh/setup-uv` and its cache support, with the cache key including `uv.lock`, `pyproject.toml`, and the runner OS. Pin Python 3.12 in each job. Keep jobs independent initially so failures are easy to identify.

## Runner choice

Ubuntu is sufficient for lint, typing, and camera-free tests and is the cheaper default. Add a macOS arm64 validation job only if dependency support or platform-specific regressions become a concern; it is useful for packaging and import checks but still does not grant local privacy permissions. Avoid making macOS a required first-iteration runner until its availability and cost are known.

Do not download `face_landmarker.task` in normal CI. The tracker has no-model import/constructor guard behavior, while actual inference requires a several-megabyte external asset. Keep tracking smoke checks that do not load the model separate from CI, or use a deliberately provisioned artifact in a later opt-in workflow. No tests should open a camera or GUI.

## Limits

CI can verify pure gesture logic, gaze math, JSON serialization, imports, lint, formatting, and static types. It cannot establish live camera availability, actual gaze accuracy, OpenCV window behavior, or macOS Camera and Accessibility permissions. Those require a human on a Mac. The first iteration should stop at these three software jobs; do not add deployment, model downloads, or hardware-dependent tests yet.

The daemon extends the headless test job with state transitions, dwell/freeze
arbitration, calibration fallback, accuracy scoring, and Unix-socket round trips
using fake cursor/voice adapters. Use short isolated temporary socket paths to
stay below macOS AF_UNIX path limits. Tests never import the live tracker or open
the camera, display, microphone, or model. The global F8 reader is tested through
an injected key-state function; real focus-independent key detection, Input
Monitoring, Accessibility injection, and Retina coordinate alignment remain
manual gates. Optional voice dependencies are owned by the voice workstream;
the daemon itself needs no extra packages or hardware CI job.