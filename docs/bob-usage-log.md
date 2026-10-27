# Bob Usage Log

## Pause reliability and head-input jitter

- Investigated pause entry points directly: eye gestures, global/preview keys,
  dashboard/MCP, queue saturation and backend failures. No live trace was
  supplied identifying the cause of the reported occurrence.
- Found that bilateral closure duration included earlier unilateral closure and
  remained active through partial reopening. Pause now uses a separate continuous
  confident-bilateral timer; ambiguous overlong release gestures are discarded.
- Head steering previously froze at the 0.30 reopen threshold even without a
  prior closure. It now uses the detector's 0.50/0.30 hysteresis. Added F8
  release debounce and visible/terminal pause reasons; real fault pauses remain.
- Automated regressions use synthetic scores/key states, not live hardware.
  Presenter checks: steer with eyes naturally open, wink/partially reopen without
  pausing, deliberately hold both eyes closed 3s, inspect the displayed reason,
  and verify F8/P/Resume. Do not assume the reported live cause is proven.
- Validation: 297 tests passed; maintained source/test/script Ruff lint and
  formatting, Pyright, JavaScript syntax and diff whitespace checks passed.

## ACP workspace-mode startup fix

- A live user screenshot showed ACP `-32602: Unknown mode: hands-free` before
  task execution. The launcher supplied the correct `bob/mode` metadata but
  omitted `--trust`; installed Bob filters workspace-scoped modes when untrusted.
- Added `--trust` to the ACP launch for the already-designated trusted repository,
  retaining the restricted `hands-free` mode. Regression coverage requires the
  trusted launch arguments, repository cwd and mode metadata, and verifies that
  a rejected mode never falls back to `agent` or sends a task prompt.
- Diagnosis used installed Bob documentation/source and fake ACP tests, not a
  live model request or desktop screenshot capture.
- Validation: 29 focused session tests passed, with Ruff lint/format, Pyright
  and diff whitespace checks passing. A live retry after daemon restart remains
  necessary to confirm the installed Bob session now loads the workspace mode.

## Automatic persistent sessions and screen context

- Inspected installed Bob Shell 2.0.6 CLI help, renderer implementation and
  packaged `ACP.md`. The CLI result lacks a task ID and has no inline-image flag.
  The runtime now uses documented ACP session creation, image prompts and
  session updates rather than guessing IDs or resuming unrelated “latest” work.
- Removed runtime blink approval, enabled automatic MCP permissions, added
  bounded incomplete-work continuation, exact idempotent on/off commands,
  separate dashboard state-setting buttons and corrected horizontal mirrored yaw.
- Screen context captures on task start and refreshes every two seconds while
  working. Inline images are sent with prompts; Bob can fetch newer frames through
  MCP. This is not unsolicited live-frame injection during a model turn.
- The new tests use a fake Bob ACP executable, synthetic image bytes and mocked
  permissions. No real Bob provider, desktop screenshot, live tracking or voice
  request was run for these changes. Follow the updated demo rehearsal.
- Final validation: 287 pytest tests passed; maintained source/test/script Ruff
  lint and format, Pyright, JavaScript syntax, daemon CLI help and diff whitespace
  checks passed. Browser checks confirmed separate on/off actions remain stable,
  disable the already-set state, preserve icons and fit a 390px viewport.
  The synthetic preview server was stopped and its port confirmed closed.
  Repository-wide lint still has the previously documented generated demo-file
  import/format issues; that output was not rewritten.

## Learning desk and icon UI

- Added native SF Symbol / local SVG icons, a separate Bob response area,
  persistent explicitly requested learning notes and source links. These are UI
  and MCP changes, not evidence that Bob has run a website-learning task.
- Added `open_website`, `read_webpage` and `save_note`, with public-HTTPS checks,
  bounded extraction, private atomic note persistence and explicit failures.
  The mode instructs Bob to treat webpage text as untrusted and save only on request.
- Browser verification used temporary synthetic notes: response/notes switching,
  literal HTML-like titles, source cards, tracking-label icon preservation and
  no horizontal overflow at 390px. Native verification rendered only the panel's
  own view with synthetic response/notes. No desktop capture was involved.
- Website fetch tests use mocked responses. Real voice/Bob teaching and note
  requests remain unverified; follow [DEMO.md](./DEMO.md) before presenting them.
- Validation after these changes: 258 pytest tests passed; Pyright, maintained
  source/test/script Ruff lint and format, JavaScript syntax and diff whitespace
  checks passed. Repository-wide Ruff still flags only the pre-existing generated
  `demo/test_Sorter.py` import ordering and formatting; it was not rewritten.
  The synthetic preview server was stopped and its temporary notes/render removed.

## Scope and attribution

This integration work was performed in VS Code using the Copilot SDK, not
inside Bob IDE or Bob Shell. Bob Shell 2.0.6 was installed later and its CLI
help and relevant installed implementation were inspected. Later, the presenter
reported a successful real Bob MCP `get_state` call and voice/blink-driven demo
file creation. The generated `demo/test_Sorter.py` was inspected and seven tests
passed locally at that stage. These are presenter-reported live actions plus
local artifact/test evidence, not an assistant-operated camera/microphone demo.
The repository's earlier spike files were already present; their authoring
tool cannot be established from this working tree, and no author or tool is
inferred for them.

## Requirements and design

- The requested interaction, architecture, safety constraints, and macOS-first
  scope are recorded in [DESIGN.md](./DESIGN.md).
- The integration pass reviewed that design, the README, accuracy notes, CI
  plan, voice notes, and existing Bob configuration before extending them.
- Bob did not participate in requirements, design, or implementation in this
  environment.

## Implementation

- The existing tracking, calibration, blink, daemon, voice, and MCP layers were
  present before this integration pass; this log does not attribute them to a
  particular tool without evidence.
- The voice-to-Bob bridge uses the installed CLI's `bob run --workspace
  <repo> --mode hands-free --format json -- <prompt>` form. It preserves the
  deliberate-blink approval guard and rejects option-like speech.
- CLI help confirmed the installed Bob supports `bob run`, `--workspace`,
  `--mode`, `--format`, and positional prompts. It does not list
  `--chat-mode`, `--hide-intermediary-output`, or `--yolo`; the bridge no longer
  passes those unsupported flags.
- The bridge, approval flow, pause cancellation, and regression tests were
  updated in this integration pass using the Copilot SDK in VS Code.
- The MCP tools for cursor movement, scrolling, clicks, and typing require
  `confirm=true`; only `get_state` is listed in `alwaysAllow`.
- The hands-free custom mode restricts edit paths to the demo scratch folder
  and omits shell-command and execute tool groups. The new demo target is
  `demo/sorter.py`.
- The presenter used Bob to create and extend tests under `demo/`. This does
  not attribute the daemon/dashboard integration code to Bob.
- The local dashboard and jitter-stabilization changes were implemented using
  Copilot SDK in VS Code. Dashboard presets reuse physical-blink approval.
  Result/tool counts come from Bob's JSON result; changed-file names come from
  before/after hashes under `demo/`, not invented tool events.

## Testing and review

- The integration audit ran `uv sync --locked --all-extras`, Ruff lint,
  Ruff format check, Pyright, and pytest on macOS arm64 / Python 3.12. The
  initial audit passed before the final hardening changes; final totals are
  recorded below only after the final validation run.
- Bob subprocess behavior is covered with a fake `bob` executable on `PATH`.
  Those tests validate argument boundaries, working directory, timeout,
  approval gating, and summary handling; they are not a real Bob run.
- Daemon and MCP tests use fake cursor/voice adapters and a temporary Unix
  socket. They do not open a camera, microphone, display, or real Bob session.
- Socket permission, request-size, cancellation, and explicit MCP confirmation
  behavior are covered by local tests. This is not a third-party penetration
  test.
- A security review found a race where pausing during approval could otherwise
  fall through to a cursor click. The daemon now revalidates state before the
  fallback click, and a deterministic regression test covers the interleaving.
- The GitHub Actions workflow is configured for Ubuntu and Python 3.12. The
  lock-file consistency check passed locally, but the workflow has not been
  run on GitHub or Linux in this environment.

## Documentation and operations

- README, demo instructions, preflight checks, and this usage log are maintained
  by the integration pass using Copilot SDK in VS Code.
- The skills use Markdown files with YAML frontmatter. The exact Bob-specific
  skill format was not confirmed in current Bob docs.
- Hooks were not configured: the Bob hook event names and configuration schema
  were not confirmed in current documentation.
- The presenter reported successful voice/blink recording after close/open
  thresholds changed to 0.50/0.30. Live gaze clicking accuracy and permissions
  have not been independently measured. The new dashboard was tested with
  hardware-free adapters in a browser; its full live flow still needs rehearsal. See
  [DEMO.md](./DEMO.md) for a manual script.

## What Bob extension points this project uses

| Extension point | Repository integration | Bob actually used it here? |
|---|---|---|
| MCP server | `.bob/mcp.json` launches `mcp_server`; daemon socket backend | Presenter showed a real Bob `get_state` response |
| Custom mode | `.bob/custom_modes.yaml` defines `hands-free` | Presenter reported file editing after absolute demo-path restriction fix |
| Skills | Calibration and setup `SKILL.md` files under `.bob/skills/` | No; host discovery was not tested |
| Hooks | None configured; documentation was unclear | No |
| Bob Shell non-interactive | Approval-gated `bob run` subprocess wrapper | Presenter reported real voice/blink-driven demo file creation; generated tests passed locally |

## Final validation record

Head-first input and native status panel (Copilot SDK in VS Code):

- Default daemon input changed to MediaPipe rotation-matrix velocity steering,
  with neutral capture and release-triggered mouth clicks. Legacy gaze remains
  opt-in; its nod/wink shortcuts do not run in head mode.
- Exact local push-to-talk tracking on/off/recenter commands bypass Bob and
  dictation. Result narration now remains a busy stage, blocking mouth/motion.
- Native AppKit nonactivating top-right HUD shares task state with the browser.
  Five synthetic status states, floating property/level, all-Spaces/fullscreen
  auxiliary flags, click-through and primary visible-frame fit were checked
  on macOS. A bitmap of only the HUD view was visually inspected, then deleted;
  no desktop screenshot, camera, audio or Bob request was used for this check.
- 226 hardware-free tests passed, including rotation direction/scale handling,
  bounded steering, neutral dead zone, mouth rearming, blocked states,
  exact local command routing and narration locking. Maintained-source Ruff
  lint/format, Pyright and JavaScript syntax checks passed.
- Full-repository Ruff still reports the generated `demo/test_Sorter.py`
  import/format issues; that output was not edited in this pass.
- Live head/mouth reliability, mirrored rotation direction and comfort still
  require presenter validation. No commit or push was performed.

Laptop-navigation/gesture extension (Copilot SDK in VS Code):

- Added confirmed MCP app opening, Google search, structured keyboard navigation,
  and explicit in-memory screen capture. No real screen capture or navigation
  was performed by the assistant.
- Added either-eye wink left-click, neutral-relative nod gaze toggle and
  head-turn/return app switching, with timeout/cooldown and suppression during
  recording, approval and processing. Live reliability is unverified.
- Added larger webcam status and wrapped command/request feedback; command and
  gesture reference is [COMMANDS.md](./COMMANDS.md).
- Maintained source Ruff lint/format, Pyright, JavaScript syntax and 196
  hardware-free tests passed, including MCP image serialization, confirmation
  refusal, dry-run, head cooldown and gesture suppression. Full-repository
  Ruff still flags the pre-existing generated demo test's import formatting.
- No commit or push was performed. App access is not allowlisted, as requested;
  no raw shell/script execution tool was introduced.

Latest dashboard/stabilization pass:

- Ruff lint/format for `src tests scripts`, Pyright and JavaScript syntax checks passed.
- 180 hardware-free project tests passed, including HTTP preset to synthetic
  blink approval to a fake executable producing an observed file change.
- An explicit run of the presenter-generated `demo/test_Sorter.py` passed eight tests.
- Full-repository Ruff lint/format flags import ordering/formatting in that
  generated demo test. That file was not modified by this pass.
- Browser checks confirmed rendering, pause/resume, and mobile overflow behavior
  with a no-op daemon and explicitly labelled synthetic results. Pointer dwell
  passed with document visibility simulated as visible because the integrated
  test browser reported a hidden page. The preview server was stopped afterwards.
- Live jitter reduction, calibration quality and real dashboard-to-Bob tasks
  remain for the presenter to verify. No commit or push was performed by this pass.

On macOS arm64 with Python 3.12.15, the final run completed:

- `uv sync --locked --all-extras`: passed; 86 packages resolved and 82 checked.
- `uv run ruff check .`: passed.
- `uv run ruff format --check .`: passed; 57 files formatted.
- `uv run pyright`: passed; zero errors, warnings, or informational findings.
- `uv run pytest -q`: passed; 117 tests.
- `uv lock --check`: passed; 86 packages resolved.

These are local software checks. They do not establish successful Ubuntu CI,
live hardware behavior, or successful real Bob Shell task execution.

The camera-free preflight command ran before Bob Shell was installed: Python
3.12, the face model, 1920x1080 calibration, and voice imports passed; Bob
Shell and an active daemon socket were absent at that time. It queried screen
size but did not open a camera or microphone.
