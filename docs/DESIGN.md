# Design Doc: Hands-Free Bob (working title)

Track: Integration – Extend Bob & Other
Status: Draft v0.1 (pre-build)

## 1. Problem

People with motor disabilities (ALS, spinal cord injury, cerebral palsy, RSI, amputation) often cannot use a keyboard or mouse. Dedicated eye-tracking hardware costs $200 to $2,000+, and software development with an AI assistant like Bob still assumes keyboard and mouse input.

## 2. Goal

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
| Developer with limited hand mobility | Looks at Bob panel, holds a long blink to start listening, says "add unit tests for this file", Bob does it, user confirms with a deliberate blink |
| Dictation | Look at a text field, dwell-click to focus, voice types into it |
| Everyday navigation | Gaze cursor, wink to right-click, voice "scroll down" |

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
    Router -->|command| BobCall[Call Bob]
    Actions --> OSI[OS input injection]
    Cursor --> OSI
    Type --> OSI
    Overlay[Status overlay]
  end

  subgraph BobExt["Bob extensions"]
    MCP[MCP server]
    Mode[Custom mode: Hands-Free Assistant]
    Skills[Skills]
    Hooks[Hooks]
  end

  BobCall -->|"bob -p ... --chat-mode"| Bob[Bob Shell / IDE]
  Bob <--> MCP
  MCP <-->|local socket| Input
  Mode --> Bob
  Skills --> Bob
  Hooks --> Bob
```

### Components

| Component | Responsibility | Tech (proposed) |
|---|---|---|
| Tracking | Face and iris landmarks, blink blendshapes | MediaPipe Face Landmarker |
| Gaze mapping | 9-point calibration, regression from eye features to screen xy | NumPy / scikit-learn |
| Smoothing | Reduce jitter | One Euro filter |
| Action engine | State machine: blink, wink, dwell to click, right-click, scroll | Python |
| OS injection | Move cursor, click, type | pyautogui / pynput / Quartz |
| Voice | Push-to-talk, offline STT | faster-whisper (or Vosk) |
| Router | Dictation vs command | Prefix rules first, LLM classification later |
| Overlay | Mode indicator, dwell ring | Lightweight always-on-top window |
| MCP server | Exposes daemon controls to Bob | Python MCP SDK, stdio |

Library choices are proposals. They must be validated in the Phase 0 spike.

## 5. Bob integration (the "extend Bob" part)

| Bob feature | Our use |
|---|---|
| MCP server (`.bob/mcp.json`) | Tools: `get_gaze_state`, `click`, `scroll`, `type_text`, `start_dictation`, `calibrate`, `set_dwell_time`, `speak` |
| Custom mode (`custom_modes.yaml`) | "Hands-Free Assistant": short replies, confirm risky actions, avoid long outputs |
| Skills (`.bob/skills/`) | `calibrate-eye-tracking`, `accessibility-setup`, `dictation-workflow` |
| Hooks | Announce or show a notification on task completion or when approval is needed |
| Bob Shell non-interactive | `bob -p "<spoken command>" --chat-mode=<slug> --hide-intermediary-output` |

Constraint from the docs: `--yolo` in non-interactive mode only works in trusted folders and cannot write outside the start directory. Destructive actions should keep a human confirmation step anyway.

### Voice to Bob sequence

```mermaid
sequenceDiagram
  participant U as User
  participant D as Input daemon
  participant B as Bob Shell
  participant M as MCP server
  U->>D: Long blink (start listening)
  U->>D: "Add tests for sorter.py"
  D->>D: STT then classify as command
  D->>B: bob -p "Add tests for sorter.py" --chat-mode=hands-free
  B->>M: tool calls (type_text, click, ...) as needed
  M->>D: perform action
  B-->>D: result summary
  D-->>U: Overlay and spoken confirmation
  U->>D: Deliberate blink (approve)
```

## 6. Interaction design

| Gesture | Action | Safeguard |
|---|---|---|
| Gaze | Move cursor | Smoothing, snap to large targets |
| Deliberate blink (about 400-600 ms) | Left click | Ignores natural blinks (about 100-300 ms) |
| Left or right wink | Right-click / alternate action | Per-eye thresholds from calibration |
| Dwell (about 1 s still) | Click | Visible progress ring, adjustable time |
| Long blink (about 1.5 s) | Start / stop listening | Overlay indicator |
| Hotkey or gesture | Pause tracking | Always available |

Accessibility notes: some users cannot blink on command, so dwell must be a first-class path. Thresholds must be per-user and adjustable.

## 7. Repo structure

```
Bob-Hackathon/
├── README.md
├── docs/
│   ├── DESIGN.md
│   ├── bob-usage-log.md        # evidence of Bob across the SDLC
│   └── accessibility.md
├── .bob/
│   ├── mcp.json
│   ├── custom_modes.yaml
│   ├── skills/
│   └── settings.json           # hooks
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
| 5. Voice to Bob | Custom mode and `bob -p` routing | End-to-end demo works |
| 6. Polish | Overlay, safety, tests, docs, video | Recorded demo, README |

Cut line if time runs short: Phases 0 to 4, plus a scripted version of Phase 5.

## 9. Using Bob across the SDLC (judging criterion)

| Stage | How Bob is used | Evidence |
|---|---|---|
| Requirements and design | Plan mode drafts this doc | This file, chat log |
| Implementation | Agent mode builds components | Commit history |
| Testing | Bob writes unit tests and landmark-replay tests | `tests/` |
| Review and security | Review of input-injection and privacy surface | Notes in `bob-usage-log.md` |
| Docs | README, accessibility guide | `docs/` |
| Ops and CI | GitHub Actions workflow | `.github/workflows/` |
| Product | The product itself extends Bob | MCP, mode, skills, hooks |

Keep `docs/bob-usage-log.md` updated as we go.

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
| Privacy | Camera and mic data | Process locally, no video stored, document this |

## 11. Hackathon positioning

### Creativity assessment (my judgment, not an official rubric)

| Dimension | Rating | Why |
|---|---|---|
| Social impact and story | High | Clear human need, easy to demo and explain |
| Technical novelty | Medium | Webcam eye control and voice dictation each exist; the combination as an extension of Bob is the novel part |
| Fit to the track | High | Uses MCP, custom modes, skills, hooks and Bob Shell together |
| Demo appeal | High if it works live, low if flaky | Gaze demos are very visual |
| Feasibility in time | Medium | Gaze accuracy is the main risk |

### Chances of winning (rough, unverified)

I don't know the number of teams, the judges or the prize structure, so these are reasoned estimates, not data.

- **Strong points:** accessibility is emotionally persuasive, it fits "push boundaries and new use cases", and a clean MCP, mode and skills structure shows real use of Bob.
- **Weak points:**
  - The scoring prefers transformation of an existing system over greenfield. We are mostly greenfield, so the extension story has to be the headline, with the eye-tracker as the proof.
  - Accessibility is a popular hackathon theme, so we have to differentiate.
  - A flaky live demo can sink the project.
- **Ways to raise the odds:**
  1. Make Bob itself hands-free end to end, not a separate app.
  2. Show Bob building something with only eyes and voice.
  3. Document SDLC use thoroughly in `bob-usage-log.md`.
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

The Face Landmarker Tasks Python API currently supports VIDEO mode, optional blendshape output, and 478 face/iris landmarks; the specified model URL responds successfully. The blink, filter, and regression paths are implemented with camera-free tests. Live webcam behavior and macOS input permissions remain unverified, and gaze accuracy has not been measured on a person or display.

Daemon follow-up (2026-10-26): the human subsequently confirmed live eye/head
tracking in the earlier spikes. The combined daemon now keeps camera/GUI work on
the main thread, with a local NDJSON socket, bounded action worker, pluggable no-op
voice hooks, dwell, deliberate/wink clicks, listening/pause gestures, and delayed
blink-safe gaze stabilization. Staggered overlapping eye closures reproduced the
two-wink bug in a synthetic test and were corrected to one bilateral gesture.
The three-second pause gesture is a concrete choice for the previously unspecified
pause gesture; left wink remains reserved. Optional snapping uses supplied target
coordinates, not application-control discovery. The preview ring replaces a
standalone overlay for this spike. No voice or MCP implementation was changed.

Real gaze accuracy and the daemon's blink-freeze/global-hotkey behavior remain
unverified live. `docs/ACCURACY.md` describes the random-target measurement mode;
no numbers are claimed until a human completes it. The wire contract is documented
in README; `get_state` retains the agreed fields and reports missing calibration.

Voice findings (2026-10-26): the independently implemented
[`eyecontrol.voice`](../src/eyecontrol/voice/README.md) exports the agreed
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

Prefix/direct-command routing is pure and local. Commands are callbacks only,
not Bob execution. Default dictation typing uses Quartz Unicode events rather
than pyautogui or clipboard mutation. A separately selectable AppKit paste
backend preserves clipboard formats, with documented paste-completion races.
Native Unicode event payload roundtrip succeeded without posting input; live
microphone, TextEdit typing, and dictation accuracy remain unverified. Final
shared-tree validation passed 95 tests (44 voice-owned), Ruff, and Pyright.
No daemon file was edited by the voice implementation.
