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

## 2026-10-26: Combined Daemon

- **Human evidence:** The human reported that eye/head tracking works live in
	Spikes 0/1. No daemon accuracy, click-safety, or blink-freeze measurement was
	supplied; those remain explicitly unverified.
- **Tools used:** The VS Code assistant used file-reading/search tools and
	`apply_patch` for the daemon, tests, and documentation. Terminal commands ran
	`uv`, Ruff, Pyright, and pytest. No IBM Bob execution, voice implementation,
	MCP implementation, or live camera session was performed for this work.
- **Implementation:** Added the pure state machine, delayed/frozen gaze path,
	One Euro reuse, dwell latch/cooldown, optional snapping, bounded worker and
	Unix socket, main-thread runner, global F8 polling, and accuracy-report mode.
	Voice hooks use a Protocol and no-op stub; the other agents' modules are untouched.
- **Regression evidence:** First added the staggered-closure synthetic case. It
	failed with WINK_LEFT where no event was expected; after the overlap fix all
	original tests and new very-long/pause cases passed. Added freeze, dwell,
	click arbitration, pause/resume, socket validation, slow/failing backend,
	calibration loading, hotkey, and known-error accuracy tests.
- **Platform findings:** macOS rejected pytest's long temporary socket paths;
	tests now use isolated short `/tmp` directories. An offscreen drawing smoke
	caught OpenCV 5 rejecting `cv2.Mat(canvas)` even though static typing passed.
	The verified ndarray overload is used with a type-only cast at that stub boundary.
- **Dependencies:** No daemon dependencies added. Kept only OpenCV contrib.
	A plain `uv sync` temporarily removed optional voice packages installed by the
	other agent; `uv sync --extra voice` restored their declared environment.
- **Validation so far:** 40 owned daemon/blink tests passed; repository pytest
	initially passed 83 tests and subsequently passed 90 as other agents added
	tests; full Pyright passed with zero errors/warnings. Daemon/action lint and
	formatting passed. The voice agent resolved its initial UP040 lint finding.
	The next shared-tree gate found UP040 in `src/mcp_server/client.py` and an
	overlong/unformatted line in `src/mcp_server/server.py`; those files were left
	to their owning agent. Repository-wide lint/format status is a moving snapshot
	during parallel development, not a daemon-owned failure. Real cv2,
	pyautogui, and Quartz imports plus offscreen ring drawing passed; CLI help
	loads without a camera/model/display.
- **Limitations:** No live camera opened, no macOS prompt approved, no input
	injected, no accuracy numbers guessed. Default blink/freeze thresholds were
	not tuned from live data. README and ACCURACY contain exact manual checks.
	No commit, push, or workflow was created.

## 2026-10-26: Voice implementation and engine investigation

- **Tool attribution:** This work was performed by the AI assistant using Copilot
  SDK in VS Code, not by a tested Bob Shell invocation. `view` read DESIGN,
  README, this log and existing code; `web_fetch` consulted the public PyPI
  descriptions for faster-whisper, MLX Whisper and Vosk; `apply_patch` wrote the
  original voice implementation, tests, demo, benchmark and documentation.
  `execution_subagent` ran package resolution/install probes, synthetic STT
  benchmarks and initial validation. Direct terminal tool calls completed final
  validation after the execution helper returned no response, and verified the
  exact native Quartz symbols. No LLM intent routing or Bob command execution
  was used or validated.
- **Scope:** Added only voice code, voice-owned tests/scripts, an optional voice
  dependency extra/lock entries (with explicit user approval), and related
  documentation. Did not modify the daemon, other agents' code, or workflows.
  Shared manifest/lock edits also include independently added MCP dependencies;
  those are not attributed to the voice work.
- **Implementation:** Added the agreed `VoiceController` protocol and `TextTyper`;
  a factory plus dependency-injected synchronous push-to-talk controller;
  sounddevice 16 kHz mono bounded memory capture; offline-only faster-whisper
  CPU/int8 tiny.en; pure configurable prefix/direct-command routing; Quartz
  Unicode injection with a typed native boundary; opt-in rich-clipboard paste
  with restoration/error-path/concurrent-copy tests. Commands are reported, not
  executed. Demo space is a tap-to-toggle terminal key, not hold-to-talk.
- **Dependency investigation:** All three STT candidates installed and imported
  on this Python 3.12.15 arm64 / M4 Max host. Versions: faster-whisper 1.2.1,
  mlx-whisper 0.4.3 / MLX 0.32.4, Vosk 0.3.44; MLX Metal was available. Research
  installs used isolated environments. Application dependencies are the optional
  faster-whisper, sounddevice, Quartz and Cocoa extra, with reasons documented
  in `src/eyecontrol/voice/README.md`.
- **Measured STT:** On generated "Hello Bob, please add unit tests for this file."
  (~2.70 s), faster-whisper's initial probe took 0.136/0.115/0.116 s; the final
  production-adapter run took 0.691/0.114/0.115 s with 9.280 s constructor time
  including imports (another run: 0.582/0.116/0.116 s and 6.964 s construction).
  MLX on the matching phrase took 0.125/0.021/0.021 s with first-call model load,
  after prior kernel compilation. Vosk batch finalization took
  0.402/0.404/0.412 s, plus 0.123 s model load with imports cached.
  Model sizes: faster-whisper snapshot 78,090,594 bytes; MLX snapshot 74,420,189
  bytes; Vosk extracted model 70,898,967 bytes (ZIP 41,205,931 bytes). Whisper
  supplied punctuation; Vosk supplied lowercase words. All recovered the words
  on this phrase. These are batch/synthetic proxies, not live end-of-speech
  measurements or representative accuracy testing.
- **Problems found, not hidden:** The guessed MLX English-tiny model repository
  returned 401/not-found; the documented multilingual tiny repository worked.
  An earlier different-phrase MLX cold call took 7.492 s and misrecognized
  "add" as "Ed"; it is not a direct comparison to the matching-phrase timings.
  PyAV 19 rejected `metadata_errors` in faster-whisper file decoding; only the
  first exploratory benchmark used a compatibility shim. Production has no
  shim and passes in-memory arrays; its reproducible benchmark uses macOS
  `afconvert`. Early lint/type checks found formatting, Python 3.12 type-alias,
  and benchmark float32 issues, all corrected. Shared `.venv` synchronization
  temporarily removed optional voice packages; final checks use isolated uv
  environments. Native probing found Quartz does not export
  `AXIsProcessTrusted`; the corrected code uses the available non-prompting
  `CGPreflightPostEventAccess`.
- **Final validation snapshot:** `uv run --isolated --extra voice ruff check .`
  passed; `ruff format --check .` reported 48 files already formatted;
  `pyright` reported zero errors/warnings; `pytest -q` passed **95 tests in
  2.72 seconds**, including **44 voice-owned tests**. Dry-run examples emitted
  Unicode dictation and Bob-prefixed command classifications, with `--dry-run`
  overriding `--type`. Native create/set/get roundtripped `café — £5! 👋`
  (13 UTF-16 units), with no `CGEventPost`. The non-prompting event permission
  check returned true on this host, but that does not establish TextEdit input.
- **Privacy and remaining checks:** Normal capture never writes audio to disk.
  Explicit synthetic benchmarks wrote temporary generated audio and removed it.
  Model caches contain public model artifacts, not recordings. No live
  microphone session, permission grant, input injection or focused TextEdit test
  was performed. Manual Microphone/Accessibility, Unicode/clipboard restoration,
  target-focus and real-speech accuracy steps are in the voice README. No commit,
  push or GitHub Actions workflow was created.

## 2026-10-26: Bob MCP Server

- **Guidance checked:** Reviewed the current [Bob IDE MCP overview](https://bob.ibm.com/docs/ide/configuration/mcp/understanding-mcp),
	[Bob Shell MCP configuration](https://bob.ibm.com/docs/shell/configuration/mcp/mcp-bobshell),
	and [Bob Shell transport guide](https://bob.ibm.com/docs/shell/configuration/mcp/server-transports).
	Bob Shell documents project `.bob/mcp.json` and global
	`~/.bob/settings/mcp.json`; project entries take precedence on name clashes.
	No separate Bob guide titled `build-mcp-server` or `configure-mcp`, nor a
	matching Bob-specific skill, was available in the current tool guidance.
- **SDK compatibility:** Bob's current MCP docs list support through protocol
	`2025-11-25` and say `2026-07-28` is not supported. The current SDK default is
	v2 and speaks the newer revision, so the project uses the official v1
	maintenance line (`mcp>=1.28,<2`), resolving to `mcp==1.30.0`. The SDK's
	`[cli]` extra was not needed.
- **Implementation:** Added an stdio MCP server with tools for every daemon
	method plus `speak`. The socket client has a two-second timeout, bounded
	newline response parsing, daemon-not-running guidance, and an optional
	`HANDS_FREE_BOB_SOCKET` override for isolated testing. Cursor coordinates
	clamp to the visible screen; text is limited to 1000 characters; click,
	right-click, and text entry require `confirm=true`. Only `get_state` is in
	`alwaysAllow`. The MCP package is included alongside `eyecontrol` in the
	wheel package list.
- **Tests:** Added an asyncio Unix-socket fake daemon. Tests invoke every MCP
	tool, exercise confirmation and range limits, check the config's
	`alwaysAllow`, and launch `uv run python -m mcp_server` over real stdio to
	call `get_state` against the fake daemon. No camera or macOS speech command
	is needed by the tests; `say` is mocked.
- **Validation:** SDK sync resolved version 1.30.0; `ruff check .` passed;
	Ruff format check passed for `src/mcp_server` and its tests; `pytest` passed
	all 95 tests; full Pyright passed with zero errors after syncing the already
	declared `voice` extra. Repository-wide `ruff format --check .` still reports
	two unrelated files (`scripts/voice_benchmark.py` and
	`src/eyecontrol/voice/README.md`); they were not reformatted.
- **Bob verification:** The `bob` executable was not on PATH, so no real Bob
	process or Bob-issued tool call was verified. The stdio subprocess test is
	not represented as Bob verification. No commit, push, or workflow was
	created.
