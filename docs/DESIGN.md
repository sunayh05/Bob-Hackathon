# Design Doc: Hands-Free Bob (working title)

Track: Integration – Extend Bob & Other
Status: Hackathon implementation and validation notes

## 1. Problem

People with motor disabilities (ALS, spinal cord injury, cerebral palsy, RSI, amputation) often cannot use a keyboard or mouse. Dedicated eye-tracking hardware costs $200 to $2,000+, and software development with an AI assistant like Bob still assumes keyboard and mouse input.

## 2. Goal

### Current automatic Bob session

The runtime now uses documented ACP (`bob acp --auto-approve --trust`) rather than
the single-shot CLI bridge for voice/dashboard tasks. It creates a new, known
session ID through `session/new`, maintains it across successful user requests
and sends inline image+text prompts. It does not infer a task ID from `bob run`
JSON (which omits it) or resume unrelated “latest” work.

Commands execute after recording stops, with no pending approval phase.
MCP permissions are automatically answered within the existing demo-only mode.
Bob runs on a separate thread from the daemon action worker so MCP callbacks
for cursor/typing cannot queue behind their own blocked Bob invocation.
Pause/close cancels the ACP process and prevents continuation; failed/cancelled
sessions are closed and the next request creates a fresh session.

ScreenContext holds one bounded JPEG in memory. It captures on task start,
refreshes every 2s while active and stops when the task ends or daemon pauses.
Each prompt includes the latest image; `screen_context` exposes newer images
and timestamps directly without queueing behind the action worker. ACP cannot
receive unsolicited images mid-turn. The provider/Bob history may retain images.
Screen Recording access is checked explicitly before capture.

Up to three prompt attempts per request, each with a 120s response timeout.
Successful `end_turn` is not proof of completion: Bob must explicitly report
`[TASK_COMPLETE]` after verification, otherwise remaining work is bounded and
reported as incomplete. This is model-reported verification, not an independent
test runner. Tool/error/limit states are surfaced rather than invented successes.
The older approval APIs/CLI tests below remain for legacy callers, not runtime UX.

Horizontal steering uses the already mirrored frame yaw without a second sign
reversal. Exact local toggle on/off commands set explicit state and are
idempotent. Separate dashboard on/off controls never change meaning under a
stationary pointer.

### Current implementation: head-first control

The default runtime is now head rotation velocity steering, not eye gaze.
Face transformation matrices supply yaw/pitch; translation and scale are
removed. A steady 1 s neutral capture replaces nine-point calibration.
Larger rotations steer faster outside a 3-degree dead zone, with speed capped
at 900 px/s and 120 ms smoothing. Mouth open/close generates one left click;
winks, gaze dwell and nod/shake navigation are inactive in head mode.
Legacy gaze remains opt-in via `--tracking-mode gaze` for comparisons.

Exact local push-to-talk commands “tracking on”, “tracking off” and
“recenter tracking” are intercepted before dictation/Bob routing. Cursor-off
does not disable blink recording or safety pause. Mouth and motion are locked
during recording, approval, task execution and result narration.

The native AppKit non-activating status panel is main-thread-owned, floats at
the primary display's top right across Spaces, and is click-through. It reads
the same bounded activity state as the optional browser dashboard; neither UI
requires screen capture. Browser controls include tracking toggle/recenter.
Both surfaces use local icons and separate Bob-response and learning-note areas.
The browser exposes full saved-note cards through the authenticated state API.
NotesStore atomically persists only explicit `save_note` requests outside the
repository at `~/.handsfree-bob/notes.json` (0600, maximum 100 notes).
Saving runs directly under the service lock rather than queueing behind the
Bob worker: Bob's MCP callback must not deadlock waiting for its own worker.
Responses alone never persist notes. Invalid stores and write failures surface
as errors rather than resetting data or claiming a successful save.

Confirmed MCP `open_website` / `read_webpage` tools support public HTTPS teaching.
The reader uses checked, pinned public IPs, hostname-verified TLS, revalidated
redirects, bounded HTML/plain text and no cookies/login/JavaScript. Retrieved
text is untrusted data for summarization, not a tool instruction source.
Reading may send content to Bob's model provider; explicitly saved notes are
the persistence exception to otherwise in-memory task data.
The large diagrams and spike sections below retain the original eye-gaze design;
see [COMMANDS.md](./COMMANDS.md) for the current default interaction.

Make Bob fully operable hands-free with a plain webcam and a microphone:

- Look to move the cursor.
- Blink, wink or dwell to click.
- Speak to dictate text or to give Bob tasks.
- Bob can operate the computer back, through MCP tools.

### Non-goals (for the hackathon)

- Medical-grade accuracy or clinical certification.
- Supporting every OS (macOS first).
- Replacing dedicated assistive hardware.

## 3. Users and key scenarios

| Scenario | Flow |
|---|---|
| Developer with limited hand mobility | Holds a long blink to start listening, says "Bob, add unit tests for this file", uses another long blink to submit, then a deliberate blink to approve Bob |
| Dictation | Look at a text field, dwell-click to focus, voice types into it |
| Everyday navigation | Gaze cursor, either wink to left-click, nod toggles gaze, head shake switches apps; confirmed MCP navigation |

## 4. System architecture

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
    Mic[Microphone] --> VAD[Voice activity and push-to-talk]
    VAD --> STT[Speech to text]
    STT --> Router{Intent router}
    Router -->|dictation| Type[Type into focused field]
    Router -->|command| Approval[Pending deliberate-blink approval]
    Approval --> BobCall[Call Bob]
    Actions --> OSI[OS input injection]
    Cursor --> OSI
    Type --> OSI
    Overlay[Status overlay]
  end

  subgraph BobExt["Bob extensions"]
    MCP[MCP server]
    Mode[Custom mode: Hands-Free Assistant]
    Skills[Skills]
  end

  BobCall -->|"bob run --mode hands-free"| Bob[Bob Shell / IDE]
  Bob <--> MCP
  MCP <-->|local socket| Input
  Mode --> Bob
  Skills --> Bob
```

### Components

| Component | Responsibility | Tech (proposed) |
|---|---|---|
| Tracking | Face and iris landmarks, blink blendshapes | MediaPipe Face Landmarker |
| Gaze mapping | 9-point calibration, regression from eye features to screen xy | NumPy / scikit-learn |
| Smoothing | Reject spikes, reduce jitter | Rolling median then One Euro filter and dead zone |
| Action engine | State machine: blink, wink, dwell to click, right-click, scroll | Python |
| OS injection | Move cursor, click, type | pyautogui / pynput / Quartz |
| Voice | Push-to-talk, offline STT | faster-whisper (or Vosk) |
| Router | Dictation vs command | Prefix rules first, LLM classification later |
| Overlay | Mode indicator, dwell ring | Lightweight always-on-top window |
| MCP server | Exposes daemon controls to Bob | Python MCP SDK, stdio |
| Local dashboard | Large controls, approval state, task results and observed demo changes | Optional loopback HTTP server; token-authenticated API; no approval endpoint |

Library choices are proposals. They must be validated in the Phase 0 spike.

The implemented dashboard (`--dashboard`) shares a bounded in-memory task
activity store with the voice bridge. Its fixed task presets enter the same
pending-blink approval path as voice requests; there is no browser execution
approval control. It displays coarse actual stages, not model reasoning.
While a task is processing, cursor actions and listening-toggle blinks are
suppressed, but the three-second pause remains available. Pause invalidates
pending/queued work; an already-running Bob subprocess may finish.

## 5. Bob integration (the "extend Bob" part)

| Bob feature | Project integration |
|---|---|
| MCP server (`.bob/mcp.json`) | `get_state`, `move_to`, `click`, `right_click`, `scroll`, `type_text`, listening controls, pause/resume, dwell control, and `speak`; machine actions require `confirm=true` |
| Custom mode (`.bob/custom_modes.yaml`) | `hands-free`: concise, spoken-friendly replies; confirmation for destructive actions; MCP and skills |
| Skills (`.bob/skills/`) | `calibrate-eye-tracking` and `hands-free-setup` |
| Hooks | Not configured; no supported event/configuration format was confirmed |
| Bob Shell non-interactive | `bob run --workspace <repo> --mode hands-free --format json -- <spoken command>` |

All recognized Bob commands wait for a deliberate blink before launching the
subprocess. Bob Shell 2.0.6 does not support `--yolo`, so the bridge does not
pass it. The process uses an argv list, a trusted repository working directory,
and a 120-second timeout. The project custom mode limits edits to the `demo/`
scratch folder and does not expose shell-command or execute groups. The
installed Bob Shell CLI help confirms `bob run`, `--workspace`, `--mode`,
`--format`, and positional prompt support. The presenter subsequently reported
successful approval-gated demo-file creation; dashboard-driven live tasks still
need manual verification.

### Voice to Bob sequence

```mermaid
sequenceDiagram
  participant U as User
  participant D as Input daemon
  participant B as Bob Shell
  participant M as MCP server
  U->>D: Long blink (start listening)
  U->>D: "Bob, add tests for demo/sorter.py"
  U->>D: Another long blink (stop listening and submit)
  D->>D: STT then classify as command
  D-->>U: Speak approval prompt
  U->>D: Deliberate blink (approve)
  D->>B: bob run --workspace repo --mode hands-free --format pretty -- prompt
  B->>M: tool calls (type_text, click, ...) as needed
  M->>D: perform action
  B-->>D: result summary
  D-->>U: Speak result summary
```

## 6. Interaction design

| Gesture | Action | Safeguard |
|---|---|---|
| Gaze | Move cursor | Smoothing, snap to large targets |
| Deliberate blink (0.45 to under 1.5 s) | Left click; approves a pending Bob command instead | Ignores natural blinks; pending approvals expire after 60 s |
| Left or right wink | Left-click at stable gaze | At least 0.12 s; gaze enabled, no pending/active task |
| Dwell (about 1 s still) | Click | Visible progress ring, adjustable time |
| Long blink (1.5 to under 3 s) | Start / stop listening; approves instead when a Bob request is pending | Explicit approval banner; approval does not require valid gaze coordinates |
| Hotkey or gesture | Pause tracking | Always available |

Accessibility notes: some users cannot blink on command, so dwell must be a first-class path. Thresholds must be per-user and adjustable.

When a Bob request is pending, approval takes priority over listening gestures:
both deliberate blink lengths (0.45 to under 3 s, followed by reopening)
approve, natural blinks do nothing, and a 3 s hold pauses and cancels.
Gaze movement and dwell clicks are suppressed during pending approval.
This state-dependent behavior needs live testing with each user's closure
durations; duration alone cannot distinguish intentional from involuntary closure.

## 7. Repo structure

```
Bob-Hackathon/
├── README.md
├── docs/
│   ├── DESIGN.md
│   ├── bob-usage-log.md        # integration and validation status
│   └── accessibility.md
├── .bob/
│   ├── mcp.json
│   ├── custom_modes.yaml
│   ├── skills/
├── src/
│   ├── eyecontrol/
│   │   ├── tracking/
│   │   ├── gaze/
│   │   ├── actions/
│   │   ├── voice/
│   │   └── overlay/
│   └── mcp_server/
├── tests/
├── scripts/
├── .github/workflows/
└── pyproject.toml
```

## 8. Phases

| Phase | Deliverable | Exit criterion |
|---|---|---|
| 0. Spike | Webcam, MediaPipe, blink detection, cursor moves | Works on your Mac, permissions sorted |
| 1. Gaze | Calibration, mapping, smoothing | Can reliably hit large targets |
| 2. Actions | Blink, wink and dwell click | Few false clicks in a 5-minute test |
| 3. Voice | Push-to-talk, STT, dictation | Text appears in the focused field |
| 4. MCP | Server registered in `.bob/mcp.json` | Bob calls a tool and the cursor moves |
| 5. Voice to Bob | Approval-gated Bob CLI and custom mode | End-to-end demo works |
| 6. Polish | Overlay, safety, tests, docs, video | Recorded demo, README |

Cut line if time runs short: Phases 0 to 4, plus a scripted version of Phase 5.

## 9. Bob integration

The repository includes an MCP server, a project custom mode, two setup skills,
and an approval-gated Bob Shell command bridge. The command bridge is tested
with a fake executable; it has not been verified against a live Bob Shell
installation. See [bob-usage-log.md](bob-usage-log.md) for validation scope and
remaining checks.

## 10. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Webcam gaze accuracy is a few degrees | Cursor imprecise | Large-target snapping, head-pose assist, calibration, magnifier |
| Natural blinks cause false clicks | Frustrating UX | Duration threshold, dwell alternative, pause gesture |
| macOS permissions | Blocks everything | Check in Phase 0 |
| STT latency | Slow voice loop | Smaller model, push-to-talk, Vosk fallback |
| Bob IDE is a GUI | Harder to automate | Make Bob Shell the primary path |
| Library or API details unverified | Rework | Phase 0 spike |
| Originality rule | Disqualification | Write all code during the event, cite dependencies, avoid copying existing projects |
| Privacy | Camera and mic data | Camera frames and captured audio stay in memory and are not persisted by default; Bob receives transcripts and its configured provider may process them remotely |

## 11. Hackathon positioning

### Creativity assessment (not an official rubric)

| Dimension | Rating | Why |
|---|---|---|
| Social impact and story | High | Clear human need, easy to demo and explain |
| Technical novelty | Medium | Webcam eye control and voice dictation each exist; the combination as an extension of Bob is the novel part |
| Fit to the track | High | Uses MCP, custom modes, skills, hooks and Bob Shell together |
| Demo appeal | High if it works live, low if flaky | Gaze demos are very visual |
| Feasibility in time | Medium | Gaze accuracy is the main risk |

### Chances of winning (rough, unverified)

The number of teams, judges, and prize structure is unknown, so these are
reasoned estimates, not data.

- **Strong points:** accessibility is emotionally persuasive, it fits "push boundaries and new use cases", and a clean MCP, mode and skills structure shows real use of Bob.
- **Weak points:**
  - The scoring prefers transformation of an existing system over greenfield. The project is mostly greenfield, so the extension story has to be the headline, with the eye-tracker as the proof.
  - Accessibility is a popular hackathon theme, so we have to differentiate.
  - A flaky live demo can sink the project.
- **Ways to raise the odds:**
  1. Make Bob itself hands-free end to end, not a separate app.
  2. Show Bob building something with only eyes and voice.
  3. Document integration and validation evidence in `bob-usage-log.md`.
  4. Pre-record a backup demo video.
  5. If possible, test with someone who has an actual accessibility need, or cite real research on assistive tech costs.
  6. Ask organizers whether open-source dependencies like MediaPipe are fine.

Honest summary: a good shot at a placement if the demo works reliably and the Bob-extension story is clear. Whether it wins depends on competition I can't see, so I'd treat this as a solid contender, not a favourite.

## 12. Open questions

1. Hardware: built-in webcam only, or an IR tracker?
2. Team size and time available?
3. Primary demo target: Bob IDE or Bob Shell?
4. Is the use of third-party open-source libraries allowed under the "original work" rule?

## Spike findings

The Face Landmarker Tasks Python API supports VIDEO mode, optional blendshape
output, and 478 face/iris landmarks; the specified model URL responds
successfully. Blink detection, filtering, and gaze regression have camera-free
tests. Earlier Spike 0/1 runs reported live eye/head tracking; live webcam
behavior, macOS input permissions, and gaze accuracy remain unverified.

The combined daemon keeps camera/GUI work on the main thread and uses a local
NDJSON socket, bounded action worker, pluggable voice hooks, dwell,
deliberate/wink clicks, listening/pause gestures, and delayed blink-safe gaze
stabilization. Synthetic tests cover staggered eye closures and the bilateral
gesture result. The three-second pause gesture is the chosen pause behavior;
either wink now left-clicks. Nod toggles gaze and a deliberate head turn/return
switches to the previous macOS app; both require open eyes and idle cursor mode.
Optional snapping uses supplied target coordinates,
not application-control discovery. The preview ring replaces a standalone
overlay for this spike.

Real gaze accuracy and the daemon's blink-freeze/global-hotkey behavior remain
unverified live. `docs/ACCURACY.md` describes the random-target measurement mode;
no numbers are claimed until manual measurement is completed. The wire contract
is documented in README; `get_state` retains the agreed fields and reports
missing calibration.

Voice findings (2026-10-26):
[`eyecontrol.voice`](../src/eyecontrol/voice/README.md) exports the
`VoiceController` protocol, `TextTyper`, and an injectable push-to-talk controller.
The factory uses sounddevice at 16 kHz mono and faster-whisper tiny.en CPU/int8,
with offline-only model loading after an explicit installation download. Audio
stays in memory in normal capture; only an explicitly requested synthetic
benchmark writes temporary generated audio, which it deletes.

All three STT candidates installed on Python 3.12 arm64 / M4 Max. On approximately
2.70 seconds of synthetic speech, faster-whisper warm transcription was
0.114–0.116 s (first production-adapter call 0.582–0.691 s); MLX tiny was about
0.021 s warm; Vosk small English was 0.402–0.412 s for full-batch finalization.
These exclude capture shutdown and are not live end-of-speech measurements.
Fresh faster-whisper construction including imports took 6.964–9.280 s, so
construct before gestures. MLX was faster warm but brought a substantially
larger research dependency environment; the transcriber protocol leaves room
for it later without adding an unused fallback now.

Prefix/direct-command routing is pure and local. The voice package reports
commands to its listener; the daemon integration in `eyecontrol.voice.bob`
implements approval-gated Bob subprocess dispatch. Default dictation typing
uses Quartz Unicode events rather than pyautogui or clipboard mutation. A
separately selectable AppKit paste backend preserves clipboard formats, with
documented paste-completion races.
Native Unicode event payload roundtrip succeeded without posting input; live
microphone, TextEdit typing, and dictation accuracy remain unverified. The final
local validation passed Ruff lint/format, Pyright, lock checking, and 117 tests
on macOS arm64 / Python 3.12.15.

## 12. Status

| Area | Built | Verified in this integration pass | Not verified |
|---|---|---|---|
| Gaze, blink, dwell, daemon | Tracking and daemon code with synthetic unit tests | State transitions, pause paths, and camera-free tests | Live camera, seat calibration, real accuracy, cursor injection, Accessibility and Input Monitoring |
| Voice | Local capture/transcription adapters and approval-gated Bob bridge | Fake audio, router, fake Bob argv/timeout/approval tests | Microphone, TextEdit dictation, speech accuracy, live `say` |
| MCP | stdio server and local Unix-socket controls | Fake daemon round trips, request bounds, mode 0600, confirmation validation | Bob MCP discovery and a Bob-issued `get_state` call |
| Bob configuration | Custom mode, two setup skills, MCP configuration; no hooks | Files inspected; MCP config schema documents `cwd` | Bob host loading, CLI `-p` compatibility, Bob-specific skill loading |
| Demo/preflight | Isolated `demo/sorter.py`, timed script, prerequisite checks | Pure preflight tests and synthetic integration tests | Full live demo and Bob task |
| CI | Ubuntu lint, type-check, and test workflow | Lock consistency and local macOS validation | GitHub/Ubuntu workflow execution |
| Privacy | Local camera/audio buffers; ignored model and calibration assets | Source and ignore rules inspected | No external privacy/security certification; Bob provider transcript handling depends on user configuration |

No live end-to-end run is claimed. Run the manual script in
[DEMO.md](./DEMO.md) before describing the product as working live.
