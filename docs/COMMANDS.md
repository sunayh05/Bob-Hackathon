# Laptop commands and gestures

## Less-sensitive head control and pause diagnostics

Head steering no longer freezes just because an otherwise open eye score drifts
above 0.30. It freezes when either eye reaches the 0.50 closed threshold, then
waits for reopening to 0.30 or below. This hysteresis avoids jittery stop/start
movement while keeping closed-eye movement and mouth clicks blocked.

The 3-second pause requires **both eyes confidently closed for the whole hold**.
Time spent winking, with one eye reopened, or hovering in the uncertain
0.30–0.50 score band does not count toward pause. Ambiguous overlong closures
are discarded rather than triggering pause or recording on release. Ordinary
blink/recording thresholds remain unchanged.

F8 pauses immediately on press and needs a stable 150ms release before another
press can toggle again. Holding it or a brief key-state bounce does not repeat.
P in the focused preview and the dashboard Pause/Resume controls remain available.

Every actual pause now exposes `pause_reason` in daemon state and shows its cause
in the HUD/dashboard, with a `Paused: ...` terminal message. Reasons distinguish
the eye hold, global F8, preview P, dashboard/MCP request, queue overflow and
backend fault. Resume clears the current reason and previous backend error;
it does not disable fault handling. Tracking loss/neutral capture and temporary
recording/task input locks are **not** global pause.

If it pauses again, record the displayed reason and terminal error rather than
changing blink thresholds blindly. Genuine camera/backend failures and queue
overflow still stop input for safety.

## Automatic task execution and screen context (current runtime)

Stop recording to send a recognized Bob command immediately; dashboard presets
also run immediately. No approval blink or per-tool permission question is used.
The MCP `confirm=true` argument remains a machine-call contract supplied by Bob,
not a question to the human. The configured MCP tools are auto-approved.
File edits remain restricted to `demo/`, without an arbitrary shell tool.

The runtime uses `bob acp --auto-approve --trust`, creates its own session through
`session/new`, and keeps that session for subsequent requests. It never resumes
an unrelated “latest” task. Each prompt includes an actual screen image;
`screen_context()` returns the latest timestamped image refreshed every two
seconds while working. Bob is instructed to inspect it after navigation.
Frames are not pushed unsolicited mid-turn. Latest-frame memory persists until
daemon exit; Bob's task history/provider may retain submitted images.

Screen Recording permission is required for Bob tasks, including in dry-run.
The launcher explicitly trusts the repository workspace so Bob can load
`.bob/custom_modes.yaml`. Without `--trust`, ACP may filter out workspace modes
and return `-32602: Unknown mode: hands-free`. The runtime never falls back to
the broader `agent` mode if the custom mode is missing or rejected.
Missing access/capture failures are explicit errors, not blank-image success.
No project screenshot files are saved. Hide private windows before recording.
At most three prompt attempts run per request, each bounded to 120 seconds;
startup operations use the same timeout. Incomplete/blocked work after the cap
is reported, not described as done. Errors/pause close the Bob process; a
subsequent request starts a new conversation. Ordinary successful requests
share the same conversation. Bob's completion marker is its own verification
report, not independent proof tests passed.

F8 / preview P / a 3-second closure pauses and cancels the active ACP task.
An OS action already started may still finish. Head/mouth input is blocked
during recording, transcription, Bob execution and narration.

Exact “toggle on/off”, “tracking on/off”, “toggle tracking on/off” and
“turn tracking on/off” set that explicit state. Optional Bob/Command prefixes
are accepted. Repeated on/off commands do not flip state or recenter.
Bare “toggle”, negations and longer sentences are not local tracking commands.
The browser uses separate on/off buttons. Head-mode nods/shakes never toggle tracking.

## Current default: head steering and mouth click

The default is now `--tracking-mode head`. Eye gaze calibration, wink/dwell
clicks and nod/shake navigation are replaced in this mode. The former gesture
table below describes only the opt-in `--tracking-mode gaze` path.

| Input | Current head-mode action |
|---|---|
| Face forward, steady for 1 second | Capture neutral rotation; seed pointer from current OS cursor |
| Rotate head left/right/up/down | Velocity steering: neutral stops, larger rotation moves faster |
| Deliberate mouth opening then closure | One left click at the stationary pointer; never Bob approval |
| Exact spoken “tracking off” / “tracking on” | Local cursor toggle, no Bob or typing |
| Exact spoken “recenter tracking” | Relearn neutral; does not enable tracking if off |
| Preview R / browser Recenter head | Relearn neutral |
| Bilateral blink 1.5–under-3 s | Start/stop recording, even with tracking off |
| Bilateral blink 0.45–under-1.5 s | No head-mode action; no approval needed |
| Eyes held closed 3 s / F8 / preview P | Pause/cancel active task |

Voice commands require `--enable-voice` and start/stop recording. They are not
always-listening. Optional “Bob,” or “Command” prefixes are accepted; other text
is routed normally. Turning tracking on does not resume a paused daemon.
Mouth opening uses `jawOpen >=0.55`, closure `<=0.25`, must last 0.35–1.5 s,
and requires 0.4 s closed to re-arm, with 0.8 s click cooldown.
Clicks and movement are blocked during recording, model
processing and result narration. Tracking loss disarms mouth clicks and neutral
capture. Ordinary conversation outside recording can still resemble this
gesture: turn tracking off or pause when not controlling the pointer.

MediaPipe facial rotation matrices, not iris positions or screen calibration,
drive steering. Defaults: 3-degree dead zone, 45 px/s/degree beyond it, maximum
900 px/s, 120 ms smoothing. Use `--head-speed` and `--head-dead-zone` to tune.
The small top-right native HUD is on by default and click-through; use the
browser dashboard for interactive controls/full text. Disable it explicitly
with `--no-status-panel`. macOS security/system overlays may still appear above it.
No screenshots are taken to populate the HUD.

## Launch and permissions

```sh
uv run python scripts/run_daemon.py --dry-run --enable-voice --dashboard
```

Start with dry-run. Remove `--dry-run` only after testing on a safe desktop:
it disables gaze mouse events, head app switching, and the new MCP app/search/
keyboard navigation effects. It does **not** disable dictation typing, approved
Bob file edits, automatic screen context, or an explicitly requested screenshot.

macOS permissions for the launching Terminal / VS Code:

- Camera: eye and head tracking.
- Microphone: voice capture.
- Accessibility: cursor, clicks, keyboard navigation and dictation.
- Input Monitoring: global F8 pause.
- Screen Recording: automatic Bob screen context and screenshot tool.
  Restart the launcher if macOS requires it.

The standalone screenshot tool uses `screenshot(confirm=true)`; automatic
session context also captures during Bob tasks as described above.
They are returned as PNG images (thumbnail fitting 1440x900), not written to
disk by this tool. Bob or its configured provider may process/store screen
content: hide passwords, private chats and other sensitive windows first.
Google search sends the query to Google in the default browser. Opening an app
can trigger that app's own startup behavior.

## Legacy gaze-only physical gestures (`--tracking-mode gaze`)

| Gesture | Result | Conditions |
|---|---|---|
| Deliberate left **or** right wink, then reopen | Left-click at stabilized gaze location | At least 0.12 s; calibrated gaze enabled, cursor mode, no pending/running task |
| Both eyes closed 1.5 to under 3 s, then reopen | Start / stop recording | No pending approval; wait for recording prompt before speaking |
| Both eyes closed 0.45 to under 1.5 s, then reopen | Legacy left-click | No Bob approval phase |
| Both eyes closed 0.45 to under 1.5 s outside approval | Legacy left-click | Calibrated gaze enabled; natural short bilateral blinks do not click |
| Both eyes held closed at least 3 s | Pause and cancel pending approval / discard recording | Always available; does not kill a running Bob process |
| Deliberate nod and return to center | Toggle gaze ON / OFF | Eye tracking remains active; voice/blink recording remains available |
| Deliberate head turn to one side and back (shake gesture) | Switch to previous app | macOS Command+Tab, not Windows Alt+Tab; works even with gaze OFF |
| Fixation for dwell duration | Left-click once, then leave target to re-arm | Gaze enabled and calibrated, cursor mode |

Head gestures need about one second facing forward to establish neutral after
startup, face loss, eye closure or any blocked state. Keep eyes open during the
gesture. Nod is a vertical excursion of approximately 10 relative degrees; shake
is a horizontal excursion of approximately 12 degrees. Return within 0.15–1.5 s;
cooldown is 2 s. These are landmark-derived approximations, not measured 3D head
angles. A diagonal excursion is ignored. Tracking gaps over 0.5 s reset detection.
Head gestures are disabled while paused, recording, awaiting approval or
processing a task. They are never execution approvals.

Use `--disable-head-gestures` if normal head movements cause accidental actions.
Physical gesture tuning still needs live per-user testing. Eye close/reopen
defaults are 0.50/0.30; changing them affects wink, recording and approval.
Turning gaze off stops gaze-driven movement, clicks and dwell, not explicit
confirmed MCP cursor actions.

Keyboard backups: **V** toggles recording in the focused preview, **P** toggles
pause, **F8 / Fn+F8** toggles pause globally, **Q / Escape / Ctrl+C** exits.
Webcam text now uses larger status lettering, a wrapped command/request label,
and shows gaze-toggle/app-switch feedback. `--debug-blink` prints eye diagnostics.

## Bob MCP tools

All tools are available through the existing `hands-free-bob` MCP server.
Restart the daemon and start a fresh Bob request to pick up changes.
The custom mode still limits file edits to the repository's `demo/` folder;
these navigation tools do not grant an arbitrary shell/script tool.

| Tool | Arguments | Behavior |
|---|---|---|
| `get_state` | none | Mode, pause, calibration, gaze position, gaze enabled, dry-run, last command, dwell duration |
| `screen_context` | none | Latest session JPEG + timestamp; refreshed every 2s while Bob works, retained until exit |
| `open_app` | `name`, `confirm` | Open **any installed app** by name, e.g. Safari, Finder, Terminal, Visual Studio Code |
| `search_google` | `query`, `confirm` | URL-encoded Google search in default browser |
| `open_website` | `url`, `confirm` | Open public HTTPS URL in default browser; dry-run validates without opening |
| `read_webpage` | `url`, `confirm` | Fetch public HTML/plain text, no cookies/login/JS; network access also occurs in dry-run |
| `save_note` | `title`, `body`, `source_url`, `confirm` | Save an explicitly requested concise learning note; source is HTTPS or empty |
| `navigate` | `action`, `confirm` | One structured shortcut from the table below |
| `screenshot` | `confirm` | Explicit current screen capture returned to Bob as an image |
| `move_to` | `x`, `y`, `confirm` | Primary-screen coordinates; clamped to screen bounds |
| `click` | `confirm` | Left click at current OS pointer |
| `right_click` | `confirm` | Right click at current OS pointer |
| `scroll` | `dy`, `confirm` | Vertical wheel delta from -1000 to 1000 |
| `type_text` | `text`, `confirm` | Type into focused app; up to 1000 characters |
| `start_listening` | none | Start recording; voice must be enabled |
| `stop_listening` | none | Stop and transcribe recording |
| `pause` | none | Pause and cancel pending approval |
| `resume` | none | Resume cursor mode |
| `set_dwell_time` | `seconds` | 0.2–10 s dwell duration |
| `speak` | `text` | macOS text-to-speech; up to 1000 characters, 30 s timeout |

`confirm` must be explicitly `true` in tool arguments; Bob supplies it for the
requested task without asking the human. Spoken commands run immediately.
New navigation/screenshot tools refuse paused or listening mode. A system call
already started may finish after pause; check the resulting screen.

### Learning notes and visual feedback

Ask “Command, open https://docs.python.org/3/tutorial/datastructures.html,
teach me how lists work, and save notes with an example.” Stop capture, verify
the result/transcript. The task runs automatically. Bob uses `open_website` and
`read_webpage`, then `save_note` only if you asked to save. Ordinary answers
stay in the response area and do not automatically become notes.

The floating HUD uses native icons for state, voice, response and notes, with
the most recent note below Bob's response. The browser has corresponding local
SVG icons and separate **Bob's response** / **Saved notes** tabs with source links.
Neither UI needs screen capture or external icon assets.

Notes persist at `~/.handsfree-bob/notes.json`, outside the repository, with
0600 file permissions. Maximum 100 notes, title 120 characters, body 2,000,
source URL 1,000. Save failures are errors, never a successful “saved” response.
No note edit/delete UI is provided yet.

The reader accepts public HTTPS on port 443 only, blocks private/loopback/
reserved destinations, checks redirects and pins each connection to its checked
IP with TLS for the original hostname. It reads at most 1 MB / 16,000 text
characters with 10-second socket timeouts and at most four requests. It does
not access a logged-in/current tab or render JavaScript. UTF-8 is assumed;
non-UTF-8 pages may display replacement characters. The site receives a request
and Bob's provider may receive the extracted text. Treat page content as
untrusted; summarize rather than copying the page.

### Navigation actions

| `navigate` action | macOS shortcut | Purpose |
|---|---|---|
| `next_tab` | Control+Tab | Next tab |
| `previous_tab` | Control+Shift+Tab | Previous tab |
| `new_tab` | Command+T | New tab |
| `close_tab` | Command+W | Close tab/window; may prompt about unsaved work |
| `reopen_tab` | Command+Shift+T | Reopen closed browser tab |
| `previous_app` | Command+Tab | Switch to previous app |
| `next_window` | Command+backtick | Cycle windows of active app |
| `address_bar` | Command+L | Focus browser address field |
| `back` / `forward` | Command+[ / Command+] | Browser history |
| `reload` | Command+R | Reload active page |
| `find` | Command+F | Find in active app |
| `escape` | Escape | Dismiss active menu/dialog |
| `enter` | Return | Activate focused control; may submit a form |
| `page_down` / `page_up` | Page Down / Page Up | Scroll by page |
| `show_desktop` | F11 | Show desktop if configured in macOS |

Shortcuts depend on the focused app and keyboard/system configuration. Tool
success means a shortcut/open request was sent, not proof the intended UI changed.
Use an explicitly requested screenshot to inspect, or verify visually.

## Example spoken requests

Start recording, say one request, stop, review transcript, then blink to approve:

- “Command, open Safari using the app tool.”
- “Command, search Google for Python sorting documentation.”
- “Command, switch to the next browser tab.”
- “Command, capture a screenshot and describe what is visible.”
- “Command, switch back to Visual Studio Code.”

No navigation has been live-verified by the assistant. Test dry-run first, then
one harmless app/tab action at a time with real input enabled. Test winks, gaze
toggle, app switch, pause and natural movement rejection before relying on them.
