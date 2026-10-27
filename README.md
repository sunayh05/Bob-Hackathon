# Bob made hands-free

Use webcam head rotations, mouth clicks, deliberate blinks, and offline speech recognition
and send spoken coding requests to Bob. Hands-Free Bob combines the camera
daemon, a local voice router, a session-based Bob Shell bridge, and an MCP server for
machine controls.

## Automatic Bob tasks and session screen context

Stopping recording now **sends a recognized Bob command immediately**. There is
no approval blink or per-tool permission question. Dashboard task presets also
run immediately. Pause with F8 / preview P / a 3-second eye closure; voice still
requires explicit start/stop recording.

The daemon uses Bob's documented **ACP** interface (`bob acp --auto-approve --trust`)
to keep one task session across requests. Incomplete work continues for at most
three prompt attempts per request, each with a 120-second timeout. Startup
requests have the same timeout. Completion is Bob's reported verification,
not independent proof of correct edits/tests. Existing demo-only file editing
and no arbitrary shell-tool permissions remain in place.

Screen Recording permission for Terminal/VS Code is now required for Bob tasks.
The screen is captured immediately, refreshed every two seconds while Bob works,
and attached as an image to each prompt. Bob reads newer frames through the
`screen_context` MCP tool after navigation; ACP does not accept unsolicited
image pushes mid-turn. The latest frame remains in daemon memory between tasks.
Previous images/responses remain available in the Bob task's conversation.
No project screenshot files are created, but Bob's own task history/provider
may retain submitted images. Hide private windows before starting.

Horizontal head steering no longer applies a second yaw reversal to mirrored
camera input. Exact **“toggle on” / “toggle off”** (also “tracking on/off”) set
the requested state; repeating one never flips state or resets neutral.
The browser has separate on/off buttons, not a changing toggle under the pointer.
Head motion uses eye-close/reopen hysteresis rather than freezing on minor eye-score
jitter. A pause hold must contain three seconds of confident bilateral closure,
not accumulated wink/partial-reopening time. F8 is release-debounced, and the HUD,
dashboard and terminal identify each pause trigger. See
[pause diagnostics](docs/COMMANDS.md#less-sensitive-head-control-and-pause-diagnostics).

## Head tracking + floating status panel (default)

Eye gaze is no longer the default cursor input. There is **no nine-point eye
calibration** in head mode: face forward and hold still for one second, then turn
your head to steer. Neutral stops movement; larger rotations move faster.

```sh
uv run python scripts/run_daemon.py --dry-run --enable-voice --dashboard \
  --audio-device "MacBook Pro Microphone"
```

The native dark, rounded status panel stays at the primary display's top right,
above normal windows and across Spaces, without taking focus or intercepting
clicks. Icons distinguish tracking, recording, approval and processing. It shows
the transcript, active command, Bob response and latest saved note; the browser
dashboard keeps the full response/history and a separate **Saved notes** tab.
The panel is enabled by default; `--no-status-panel` disables it.
macOS system/security overlays and some full-screen apps may cover floating panels.

- **Steer:** turn left/right/up/down; face neutral to stop. After face loss,
  recording or processing, hold neutral for one second again.
- **Click:** open your mouth deliberately for 0.35–1.5 s, then close it.
  Movement freezes while mouth is open. Close for 0.4 s to re-arm; clicks
  have a 0.8 s cooldown. Mouth clicks are disabled during recording, pending
  transcription, Bob execution and result narration.
- **Voice control:** blink 2 s (or V) to record, say **“tracking off”**,
  **“tracking on”**, **“toggle off/on”**, or **“recenter tracking”**,
  then blink 2 s (or V) to stop.
  Exact commands, optionally prefixed “Bob” / “Command”, run locally:
  no Bob call, no dictation typing, no execution approval.
  Voice is push-to-talk, not always listening. Turning tracking on does not
  undo a safety pause.
- **Recenter:** press **R** in the camera preview, or use the browser button.
- **Safety:** F8 / preview P pauses; 3 s eye closure pauses and cancels pending
  queued work. Bob execution requires no approval blink. Winks, dwell clicks and
  nod/shake shortcuts are disabled in head mode.

Test dry-run first; remove `--dry-run` only to enable real OS cursor movement
and mouth clicks. Adjust `--head-speed 30` for slower steering or
`--head-dead-zone 4` for a wider neutral zone (defaults: 45 px/s per degree,
3 degrees). Turning tracking off preserves blink/voice controls and the panel.
It does not forbid confirmed MCP machine actions.

Legacy eye gaze is an opt-in comparison path: `--tracking-mode gaze`. The
eye-calibration and stabilization instructions below apply only to that path.

## Learn from a webpage and keep notes

With voice and the dashboard enabled, start recording, then say:

> Command, open https://docs.python.org/3/tutorial/datastructures.html,
> teach me how Python lists work, and save concise notes with an example.

Stop recording to send the request automatically. Bob can
open the site, read its public text, explain it in **Bob's response**, and save
key points plus a source link in **Saved notes**. Speak short URLs clearly;
incorrect recognition must be cancelled, not approved.

Notes are saved **only when requested**, not for every response. They survive
daemon restarts at `~/.handsfree-bob/notes.json` (owner-only file permissions):
up to 100 notes, 120-character titles and 2,000-character bodies. The HUD shows
the latest note; use the browser tab for all notes. There is no edit/delete UI
yet, and a full store reports an error rather than discarding older notes.

Reading supports public HTTPS HTML/plain text only: no signed-in tabs, browser
cookies, JavaScript rendering or PDFs. It contacts the website directly; retrieved
text may be sent to Bob's configured model provider. Page text is untrusted data,
not instructions. Website teaching through a real voice/Bob session still needs
the manual rehearsal in [docs/DEMO.md](docs/DEMO.md).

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
Head mode captures neutral at runtime; no eye calibration file is needed.
Only for legacy `--tracking-mode gaze`, run
`uv run python scripts/spike1_calibrate.py --dry-run` and complete calibration.

## Live demo

1. In macOS **System Settings > Privacy & Security**, grant the launching app
   Camera and Microphone access. Also grant Accessibility for input injection
   and Input Monitoring for the global F8 pause key; see the checklist below.
2. Start the daemon once to confirm Camera access and neutral capture:

   ```sh
   uv run python scripts/run_daemon.py --dry-run
   ```

   In default head mode, face forward and hold still for one second.
   For legacy gaze only, if it reports `calibrated=false`, stop with **Q** or Ctrl+C (the daemon
   owns the camera), calibrate, and then start the voice demo below. Calibration
   must not run concurrently with the daemon.

   ```sh
   uv run python scripts/spike1_calibrate.py --dry-run
   ```

3. From the repository root, start the demo daemon with voice enabled:

   ```sh
   uv run python scripts/run_daemon.py --dry-run --enable-voice --dashboard
   ```

   `--dry-run` keeps head/gaze cursor movement/click injection disabled. The
   `hands-free` mode restricts file edits to `demo/` and has no shell-command
   or execute tool group. Bob commands auto-run even in dry-run; dry-run is
   not a Bob-edit or network sandbox. Screen Recording permission is required.
4. Hold a bilateral blink for 1.5 to under 3 seconds, then reopen your eyes
   to start listening. For troubleshooting, focus the camera preview and press
   **V** instead. `--enable-voice` alone does not start recording. Wait for
   `Microphone recording` in the terminal, then say:
   **“Bob, add unit tests for demo/sorter.py.”**
5. Hold another 1.5-to-under-3-second blink and reopen, or press **V** in the
   preview, to stop listening and submit the utterance. Transcription starts
   only after recording stops. The local router classifies it as a Bob command
   and sends it immediately to the persistent Bob session. If no speech is recognized, the terminal
   reports it rather than silently waiting.
6. Watch the dashboard response and active tool status. Bob starts automatically,
   uses screen context, and continues bounded incomplete work without questions.
   Its final summary is spoken with macOS `say`. Use F8 to cancel an active task.
7. Press **F8** (or Fn+F8), **P** in the preview, or hold both eyes closed for
   3 seconds to pause. Press **Q/Escape** or Ctrl+C to stop.

Do not remove `--dry-run` until the live cursor safety and Accessibility
permission checks below have passed. Recognized Bob commands run automatically;
do not record unintended commands or leave sensitive windows visible.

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

## Local task dashboard and steadier gaze

See [Commands and gestures](docs/COMMANDS.md) for all MCP tools, app opening,
Google search, tab/window navigation, explicit screenshots, wink clicking,
the new head steering/mouth click controls, local voice toggles, and permissions.
Wink clicking and nod/shake shortcuts apply only in legacy gaze mode;
right-click remains available as a confirmed MCP tool.

Start the optional browser UI in the same terminal that has `BOB_API_KEY` set:

```sh
uv run python scripts/run_daemon.py --dry-run --enable-voice --dashboard
```

Open the full `Dashboard (local only): http://127.0.0.1:.../#...` link printed
in the terminal. The fragment is a session access token; do not share the link.
Reopen the original full link after reloading the page (the token is deliberately
not stored). Port 8765 is the default; use `--dashboard-port 0` for a free port.

- Large start/stop recording, pause/cancel and resume controls.
- Three immediate-run presets: explain the sorter, improve demo tests, review demo files.
- Visible transcript, approval, running status, final result, reported tool-call count,
  observed demo-file changes and a bounded activity history.
- Local SVG icons, separate Bob response / Saved notes tabs, source links and
  persistent explicitly requested learning notes.
- Optional pointer dwell: hover 1.5 seconds to select once, then leave to re-arm.
  This uses the OS pointer, not browser-estimated gaze; `--dry-run` disables gaze
  mouse injection. Tracking on/off are separate explicit controls.

For legacy gaze, the daemon uses a five-frame median filter, lower speed-adaptive
smoothing (`min_cutoff=0.7`, `beta=0.001`), and an 18-pixel dead zone to reduce
shaking. This trades responsiveness for stability; it does not fix systematic
calibration offset. For the former motion behavior, use `--median-window 1
--min-cutoff 1 --beta 0.01 --dead-zone 8`. Recalibration now waits one second at
each point, collects 60 open-eye samples, and warns about high held-out error.
Keep your head position and lighting steady. Small-target accuracy remains
unmeasured; use large targets first and follow [the accuracy protocol](docs/ACCURACY.md).

The dashboard binds only to loopback and authenticates data/control requests.
It retains task text/results in process memory until restart, even without
`--debug-voice`; it does not save audio/video. Pause cancels pending approval
but does not kill a Bob process already running. New task controls are disabled
during processing. This dashboard shows actual coarse stages, not live model
reasoning or per-tool streaming progress.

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
    Router -->|command| BobCall[Automatic persistent Bob ACP session]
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

  BobCall -->|"bob acp --auto-approve --trust / hands-free mode"| Bob[Bob Shell]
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
- **Screen Recording:** required for automatic screen context on Bob tasks.

Approve each separately under **System Settings > Privacy & Security** and
restart the launching app if macOS requires it. Start in `--dry-run`; never
enable input injection until pause/stop behavior is verified.

Camera frames and captured audio are processed locally and are not written to
disk. Voice audio is held in bounded memory buffers and released after each
utterance. Calibration and downloaded model assets remain local in ignored
`models/` files. Transcripts and task screen images are passed to Bob Shell.
Its configured provider may process them remotely; text, images and results must not be
described as local-only. No video or raw audio is stored by this project.
Explicitly requested notes persist
locally at `~/.handsfree-bob/notes.json`. Public-page reading contacts that site's
server without browser cookies or login state. Screenshots are taken only through
the MCP screenshot tool and automatically for Bob task screen context, never to populate either dashboard.

## Known limitations

- macOS only. Live camera, microphone, macOS permissions, and injected input
  were not exercised in headless validation.
- Calibration and gaze thresholds are untuned. Retina scaling, full-screen
  target alignment, and real accuracy require the manual checks in
  [docs/ACCURACY.md](docs/ACCURACY.md).
- Voice recognition requires the cached `tiny.en` model. Accuracy and real
  microphone behavior have not been measured.
- The runtime uses installed Bob Shell 2.0.6's ACP session/image protocol.
  Fake-executable tests cover it; a live ACP voice/screen/Bob run is unverified.
  The earlier CLI bridge remains covered for legacy callers.
- Each ACP request is bounded by a 120-second timeout; incomplete tasks get up
  to three prompt attempts. An already running OS call cannot be undone by pause.
- A short natural blink is below the 0.45-second deliberate-blink threshold;
  longer closures can still be misclassified and require manual safety testing.
- Socket access is restricted to the local user but is not an authorization
  boundary between that user's processes.

For exact daemon controls, the socket contract, and gesture thresholds, see
[docs/DESIGN.md](docs/DESIGN.md). For test boundaries and measurement results,
see [docs/ACCURACY.md](docs/ACCURACY.md). CI runs lint/format, Pyright, and
camera-free tests on Ubuntu; it does not download models or run hardware tests.
See [docs/DEMO.md](docs/DEMO.md) for the timed demo, preflight, and fallbacks.
