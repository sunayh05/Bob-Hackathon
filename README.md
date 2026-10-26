# Bob made hands-free

Use a webcam, deliberate blinks, and offline speech recognition to control gaze
and send spoken coding requests to Bob. Hands-Free Bob combines the camera
daemon, a local voice router, a protected Bob Shell bridge, and an MCP server for
machine controls.

## Setup

Requires macOS, Python 3.12, `uv`, a configured Bob Shell installation, a
webcam, and a microphone. From the repository root:

```sh
uv sync --locked --all-extras
uv run python scripts/download_model.py
uv run python scripts/voice_demo.py --download-model
```

The two model commands download the MediaPipe Face Landmarker asset and the
offline `tiny.en` speech model. The assets are not committed. At runtime, voice
recognition uses the cached model only; it does not download one implicitly.
Before the demo, run `uv run python scripts/spike1_calibrate.py --dry-run` in a
logged-in desktop session and complete the on-screen calibration.

## Live demo

1. In macOS **System Settings > Privacy & Security**, grant the launching app
   Camera and Microphone access. Also grant Accessibility for input injection
   and Input Monitoring for the global F8 pause key; see the checklist below.
2. Start the daemon once to confirm Camera access and inspect its calibration
   status:

   ```sh
   uv run python scripts/run_daemon.py --dry-run
   ```

   If it reports `calibrated=false`, stop it with **Q** or Ctrl+C (the daemon
   owns the camera), calibrate, and then start the voice demo below. Calibration
   must not run concurrently with the daemon.

   ```sh
   uv run python scripts/spike1_calibrate.py --dry-run
   ```

3. From the repository root, start the demo daemon with voice enabled:

   ```sh
   uv run python scripts/run_daemon.py --dry-run --enable-voice
   ```

   `--dry-run` keeps gaze cursor movement/click injection disabled. The
   `hands-free` mode restricts file edits to `demo/` and has no shell-command
   or execute tool group. Bob Shell 2.0.6 does not support `--yolo`; the
   deliberate-blink approval gate is enforced by the daemon. Review the
   recognized request before approving.
4. Hold a bilateral blink for 1.5 to under 3 seconds, then reopen your eyes
   to start listening. For troubleshooting, focus the camera preview and press
   **V** instead. `--enable-voice` alone does not start recording. Wait for
   `Microphone recording` in the terminal, then say:
   **“Bob, add unit tests for demo/sorter.py.”**
5. Hold another 1.5-to-under-3-second blink and reopen, or press **V** in the
   preview, to stop listening and submit the utterance. Transcription starts
   only after recording stops. The local router classifies it as a Bob command
   and speaks an approval prompt. If no speech is recognized, the terminal
   reports it rather than silently waiting.
6. Wait for `Awaiting approval` / `APPROVE BOB`. Deliberately close both eyes
   for 0.45 to under 3 seconds and reopen to approve. While approval is pending,
   this takes priority over starting recording; gaze coordinates are not needed.
   Bob runs from
   the repository directory, then its text summary is spoken with macOS `say`.
   Wait up to 60 seconds to cancel rather than approving.
7. Press **F8** (or Fn+F8), **P** in the preview, or hold both eyes closed for
   3 seconds to pause. Press **Q/Escape** or Ctrl+C to stop.

Do not remove `--dry-run` until the live cursor safety and Accessibility
permission checks below have passed. Any recognized Bob command still requires
the deliberate approval blink.

### Backup plan

If camera or microphone access is unavailable on stage, stop the daemon with
Ctrl+C and do not troubleshoot permissions live. Show the headless evidence:

```sh
uv run pytest tests/test_bob_integration.py tests/test_daemon_core.py
uv run python scripts/voice_demo.py --dry-run --text "Bob, add unit tests for sorter.py"
```

The fake executable test demonstrates the exact Bob argument vector, trusted
working directory, timeout, and blink approval gate. The dry-run voice command
demonstrates routing only; neither is an end-to-end hardware demo.

## Architecture

The project uses the architecture described in [docs/DESIGN.md](docs/DESIGN.md):

```mermaid
flowchart TB
  subgraph Input["Input daemon (Python)"]
    Cam[Webcam] --> FT[Face and iris tracking]
    FT --> Cal[Calibration and gaze mapping]
    Cal --> Smooth[Smoothing filter]
    FT --> Blink[Blink and wink detector]
    Smooth --> Cursor[Cursor controller]
    Blink --> Actions[Action engine]
    Smooth --> Dwell[Dwell detector]
    Dwell --> Actions
    Mic[Microphone] --> VAD[Push-to-talk capture]
    VAD --> STT[Offline speech recognition]
    STT --> Router{Intent router}
    Router -->|dictation| Type[Type into focused field]
    Router -->|command| Approval[Deliberate-blink approval]
    Approval --> BobCall[Bob Shell subprocess]
    Actions --> OSI[OS input injection]
    Cursor --> OSI
    Type --> OSI
    Overlay[Status overlay]
  end

  subgraph BobExt["Bob extensions"]
    MCP[MCP server]
    Mode[Hands-Free custom mode]
    Skills[Setup and calibration skills]
  end

  BobCall -->|"bob run --mode hands-free"| Bob[Bob Shell]
  Bob <--> MCP
  MCP <-->|local socket| Input
  Mode --> Bob
  Skills --> Bob
```

## Safety, permissions, and privacy

macOS permission checklist for the terminal or VS Code host that launches the
daemon:

- **Camera:** capture and gaze tracking.
- **Microphone:** voice capture.
- **Accessibility:** only needed for live OS input injection (typing/cursor).
- **Input Monitoring:** needed for focus-independent global F8 detection.

Approve each separately under **System Settings > Privacy & Security** and
restart the launching app if macOS requires it. Start in `--dry-run`; never
enable input injection until pause/stop behavior is verified.

Camera frames and captured audio are processed locally and are not written to
disk. Voice audio is held in bounded memory buffers and released after each
utterance. Calibration and downloaded model assets remain local in ignored
`models/` files. The transcript is passed to Bob Shell, whose configured model
provider may process it remotely; command text and Bob's result must not be
described as local-only. No video or raw audio is stored by this project.

## Known limitations

- macOS only. Live camera, microphone, macOS permissions, and injected input
  were not exercised in headless validation.
- Calibration and gaze thresholds are untuned. Retina scaling, full-screen
  target alignment, and real accuracy require the manual checks in
  [docs/ACCURACY.md](docs/ACCURACY.md).
- Voice recognition requires the cached `tiny.en` model. Accuracy and real
  microphone behavior have not been measured.
- The Bob bridge uses the installed Bob Shell 2.0.6 `bob run` flags. The
  argument vector is covered with a fake executable; a live voice-to-Bob run
  has not been performed.
- Bob execution is bounded by a 120-second timeout. An already running OS call
  cannot be interrupted by pause.
- A short natural blink is below the 0.45-second deliberate-blink threshold;
  longer closures can still be misclassified and require manual safety testing.
- Socket access is restricted to the local user but is not an authorization
  boundary between that user's processes.

For exact daemon controls, the socket contract, and gesture thresholds, see
[docs/DESIGN.md](docs/DESIGN.md). For test boundaries and measurement results,
see [docs/ACCURACY.md](docs/ACCURACY.md). CI runs lint/format, Pyright, and
camera-free tests on Ubuntu; it does not download models or run hardware tests.
See [docs/DEMO.md](docs/DEMO.md) for the timed demo, preflight, and fallbacks.
