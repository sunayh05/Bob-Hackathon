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

## Combined Daemon

From the repository root:

```sh
uv run python scripts/run_daemon.py --dry-run
uv run python scripts/run_daemon.py --accuracy-targets 9 --seed 42
```

The human has confirmed live eye/head tracking in the earlier spikes. The combined
daemon's click safety, global hotkey, blink freeze, and accuracy still require live
verification. Accuracy mode forces dry-run and appends measured results to
[docs/ACCURACY.md](docs/ACCURACY.md) only after completing every target.

The daemon loads `models/gaze_calibration.json` without rewriting it. Missing,
invalid, non-finite, or different-screen calibration disables gaze control and
sets `calibrated=false`. Run Spike 1 to create a matching calibration. Coordinates
use the primary display's logical pixels (the same units as PyAutoGUI); Retina and
full-screen OpenCV alignment must be checked manually. Webcam input is mirrored to
match Spike 1, and blink labels are swapped back to anatomical left/right.

### Controls and Defaults

- Deliberate bilateral blink, 0.45 to under 1.5 s: left click on reopening.
- Right wink, at least 0.12 s: right click; left wink and natural blink: no action.
- Bilateral blink, 1.5 to under 3 s: toggle listening on reopening.
- Hold both eyes closed for 3 s: pause, once per hold, without a release click.
- F8 (possibly Fn+F8): global pause/resume, polled on a separate safety thread.
- P in the preview: pause/resume. Q, Escape, window close, or terminal Ctrl+C: exit.
- Dwell: remain within 35 px for 1 s; one click per fixation, with 0.8 s shared
  click cooldown. Move outside the radius to re-arm. The preview shows progress.

Pause stops listening and invalidates queued input; resume returns to cursor mode.
Listening disables gaze movement and clicks. An already executing OS/voice call
cannot be interrupted; hooks must return promptly. Ctrl+C exits without waiting
indefinitely for an unresponsive hook. PyAutoGUI's corner failsafe remains disabled
by its existing adapter, so verify the stop paths before enabling injection.

Blink scores default to close 0.65 / open 0.40. Cursor freeze begins earlier, at
either score >=0.45, with reopen hysteresis 0.25. Output is delayed by 80 ms so
pre-blink samples can be discarded, then held through closure and 150 ms recovery.
These are **untuned defaults**, not live-validated settings. Overlapping staggered
eye closures now form a single bilateral gesture; the old
`bilateral_window_seconds` field is retained for API compatibility but no longer
splits overlapping closures into winks.

One Euro defaults are min_cutoff=1.0 and beta=0.01, with an 8 px dead-zone. Optional
edge snapping and explicit target-center snapping are disabled by default. Example:
`--edge-margin 12 --snap-radius 30 --snap-target 500 300`. These are configured
coordinates, not discovered application controls. Use `--help` for timing, score,
and smoothing options. No calibration or model assets are committed.

### Local Socket Contract

One process runs camera capture, inference, and every OpenCV GUI call on the main
thread. A separate Unix socket server listens at `/tmp/handsfree-bob.sock` (mode
0600); a serialized worker performs OS actions and voice hooks. The camera only
submits nonblocking intents. Movement is coalesced; the action queue is bounded
to 64 jobs and the socket to 8 clients, with 8192-byte newline-terminated requests.
Idle reads and action waits time out after 2 s; stale gaze actions expire after
300 ms. A frame gap over 500 ms discards partial gestures and dwell progress.

Each request is `{"id":1,"method":"get_state","params":{}}` followed by a newline.
Replies are `{"id":1,"result":...}` or `{"id":1,"error":"..."}` plus a newline.
`get_state` returns exactly `mode`, `paused`, `calibrated`, `gaze`, and
`dwell_seconds`; gaze is a two-element list or null. Preview-only ring/freeze/error
fields are available through the internal service snapshot, not the wire state.

| Method | Exact params | Result |
|---|---|---|
| get_state | `{}` | State object |
| move_to | `{"x":100,"y":200}` | true |
| click / right_click | `{}` | true |
| scroll | `{"dy":-3}` | true; signed wheel steps |
| type_text | `{"text":"hello"}` | true; invokes voice typing hook |
| start_listening / stop_listening | `{}` | true; invokes voice lifecycle hook |
| pause / resume | `{}` | true |
| set_dwell_time | `{"seconds":1.2}` | true |

Parameters must match exactly. Coordinates must be finite and inside the primary
screen; booleans are not numeric inputs. Scroll is an integer in [-1000, 1000],
dwell time is [0.2, 10] seconds, and text is at most 4096 characters (also subject
to the request byte limit). Pause refuses input commands. Explicit socket cursor
commands do not require gaze calibration. A timeout cancels queued work but an
already executing action may still finish. Only trusted same-user clients should
connect; the socket is not an authorization boundary between apps sharing a user.

`eyecontrol.daemon.service.VoiceController` defines `start()`, `stop()`, and
`type_text(text)`, all returning None. Pass an implementation as
`DaemonService(core, cursor, voice=controller)`. The runner deliberately uses
`NoOpVoiceController`: listening state changes work, but **no audio is recorded
and no text is typed**, even if a request returns true. Voice/MCP implementation
and wiring remain owned by their agents. No new daemon dependencies were added;
Quartz hotkey polling uses PyAutoGUI's existing PyObjC dependency.

Existing socket paths are never automatically removed. If startup reports one,
stop the owning daemon first (`lsof -U | grep handsfree-bob.sock` can help); remove
`/tmp/handsfree-bob.sock` manually only after confirming it is stale.

### Manual Safety Check

1. Run the daemon with `--dry-run`. Approve Camera access for the launching app.
2. Keep gaze on a large target and blink naturally, deliberately, and with each
	eye. Check the logged click position stays at the pre-blink position, right
	wink is anatomical right, and only one click is logged per deliberate blink.
3. Hold gaze still to test dwell, then blink near the dwell deadline. Confirm no
	double click and no repeat dwell click until gaze leaves the fixation radius.
4. Test 1.5 s listening toggles and 3 s pause; neither should produce a click.
	Test F8 with another app focused, P in preview, and Ctrl+C in the terminal.
	If global F8 is not detected, enable Input Monitoring for the launching app
	under Privacy & Security and restart it; do not enable injection until verified.
5. Run without `--dry-run` only on a safe desktop after granting Accessibility
	permission. Compare `--pre-blink-seconds 0` with the 0.08 default and record
	whether blink-related jumps improve. Camera, hotkey, and injection behavior
	cannot be established by the headless tests.
