# CI Plan

## First iteration

Implemented in `.github/workflows/ci.yml`, run three independent GitHub Actions
jobs on pushes and pull requests:

- **Lint and format:** install with `uv sync --locked --all-extras`, then run
  `uv run ruff check .` and `uv run ruff format --check .`.
- **Type check:** run `uv run pyright src/ scripts/`.
- **Tests:** run `uv run pytest`; tests use synthetic blendshape sequences,
  fake audio/transcription, and a fake Bob executable.

Use `astral-sh/setup-uv` with caching and a dependency glob for `uv.lock` and
`pyproject.toml`. Pin Python 3.12 in each job. All extras are installed so voice
and MCP dependencies are not silently omitted; Cocoa and Quartz are
Darwin-specific dependencies and are skipped by their platform markers on
Ubuntu. Keep jobs independent initially so failures are easy to identify.

## Runner choice

Ubuntu is sufficient for lint, typing, and camera-free tests and is the cheaper default. Add a macOS arm64 validation job only if dependency support or platform-specific regressions become a concern; it is useful for packaging and import checks but still does not grant local privacy permissions. Avoid making macOS a required first-iteration runner until its availability and cost are known.

Do not download `face_landmarker.task` or the voice recognition model in normal
CI. Tracking inference requires an external asset; voice recognition is tested
with injected transcribers and fake audio. No tests should open a camera,
microphone, GUI, or actual Bob Shell process.

## Limits

CI can verify pure gesture logic, gaze math, JSON serialization, imports, the
argument-safe Bob wrapper with a fake executable, lint, formatting, and static
types. It cannot establish live camera/microphone availability, actual gaze
accuracy, OpenCV window behavior, Bob Shell CLI compatibility, or macOS
permissions. Verify those manually on a Mac. Do not add deployment, model
downloads, or hardware-dependent tests.

The daemon extends the headless test job with state transitions, dwell/freeze
arbitration, calibration fallback, accuracy scoring, and Unix-socket round trips
using fake cursor/voice adapters. Use short isolated temporary socket paths to
stay below macOS AF_UNIX path limits. Tests never import the live tracker or open
the camera, display, microphone, or model. The global F8 reader is tested through
an injected key-state function; real focus-independent key detection, Input
Monitoring, Accessibility injection, and Retina coordinate alignment remain
manual gates. Voice packages are installed in CI, but their real microphone,
Quartz input injection, and local model execution remain manual gates.