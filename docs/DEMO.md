# Three-minute demo

## Current automatic-session rehearsal (supersedes approval steps below)

Live ACP/model/screen-capture behavior is unverified. Automated coverage uses a
fake Bob executable, synthetic images and no hardware/network.

1. Enable Camera, Microphone, Accessibility, Input Monitoring and **Screen
   Recording** for the launching Terminal/VS Code. Hide private windows.
2. Launch with the command below. Face forward for one second, turn left/right:
   confirm left steers left and right steers right. Mouth-open/close clicks.
3. Record “toggle off”, stop capture, confirm OFF. Repeat: it must stay OFF.
   Record “toggle on” twice: it must stay ON without repeated neutral resets.
   Ordinary head movement must not toggle state. Test separate browser buttons.
4. Record “Command, open Safari and search Google for Python lists”, then stop.
   Bob should start immediately, without a blink or permission prompt. Confirm
   actual navigation and that Bob describes the resulting screen accurately.
5. Ask a multi-step follow-up referring to the previous task. Confirm session
   context is retained. The response and tool status should remain visible while
   working. Incomplete work gets at most three attempts, not an infinite loop.
6. During a task, F8 pause: capture/ACP work should stop; it must not start a
   continuation. Resume permits new tasks but does not silently restart cancelled work.
7. Test missing Screen Recording permission in a safe rehearsal: the task must
   error before running with an imaginary/blank screenshot. Restart the launcher
   after restoring permission.
8. Rehearse the learning-notes example below with **no approval blink**. Task
   presets also execute immediately. `--dry-run` prevents OS pointer/navigation
   effects, not Bob edits, screen capture, public website access or provider usage.

## Current head-first demo (supersedes eye-calibration steps below)

```sh
uv run python scripts/run_daemon.py --dry-run --enable-voice --dashboard \
  --audio-device "MacBook Pro Microphone"
```

1. Face forward and hold still for one second; the top-right floating HUD changes
   from neutral capture to ready. No nine-point eye calibration is required.
2. Check dry-run steering, then restart without `--dry-run` in a safe desktop
   session. Turn to steer and return neutral to stop. If direction/speed is wrong,
   pause and report it rather than attempting sensitive targets.
3. Open your mouth deliberately for about half a second, then close to click
   once. Brief speech-like openings and very long holds should not click.
4. Record “tracking off” using blink/V start/stop; head and mouth must stop
   controlling the pointer. Record “tracking on”; neutral capture restarts.
   Neither command should invoke Bob or type into another app.
5. Say “recenter tracking” with the same push-to-talk flow if your resting pose
   changes. Preview R and the browser button are backups.
6. Give a Bob task and stop capture to send immediately.
   Mouth/head cannot click or steer during processing/result narration.
7. Test face loss, F8 pause and ordinary movement rejection before relying on
   live input. Keep the HUD visible over a second app/Space; the browser retains
   longer transcripts/results. No screenshot is needed for either UI.

Head pointer/mouth behavior still needs live testing by the presenter. The
native HUD itself was smoke-tested with synthetic data, not a live Bob task.
Legacy gaze calibration instructions below require `--tracking-mode gaze`.

## Learning desk rehearsal (live voice/Bob flow unverified)

1. Restart with `--enable-voice --dashboard`, open the full printed token-bearing
   dashboard URL, and check the new icons and **Bob's response / Saved notes** tabs.
2. Record: “Command, open https://docs.python.org/3/tutorial/datastructures.html,
   teach me how Python lists work, and save concise notes with an example.”
3. Stop recording to send immediately. Check the transcript; pause promptly on
   incorrect recognition. Public website/model access and screen context are enabled.
4. Verify the browser opens the page, Bob provides an explanation citing the URL,
   and **Saved notes** gains one note with key points/example/source. Check the
   HUD's response and latest-note preview. A browser-open confirmation alone
   does not establish that the page was read.
5. Ask a second explanation **without** asking to save. The response should
   change but the notes count should not.
6. Stop/restart the daemon and reopen its new dashboard URL. Verify the note
   remains, while transient transcript/activity reset. Notes live at
   `~/.handsfree-bob/notes.json`; do not store secrets in them.
7. Test a private URL or unsupported PDF: it should report a reading failure,
   not invent a successful lesson/save. Use a public static page as fallback;
   signed-in and JavaScript-only sites are unsupported.

Automated tests mock webpage access/Bob. UI previews use clearly labelled
synthetic notes and a temporary store, not live learning or the presenter's notes.

## Optional dashboard presentation

For the newer laptop controls and gesture reference, see [COMMANDS.md](./COMMANDS.md).
Before demoing real input: in dry-run wink each eye and check `DRY RUN click()`;
face forward with eyes open for one second, nod and return to check Gaze OFF/ON;
turn your head to one side and return to check `DRY RUN switch_app()`.
Ordinary motion, winks during approval, and head gestures during recording must
not approve or switch apps. Then test one real app/tab operation in a safe
browser window with dry-run disabled. For screenshot rehearsal, hide sensitive
content, grant Screen Recording, explicitly request capture and verify Bob
receives an image. None of these live checks was performed by the assistant.

Start with `uv run python scripts/run_daemon.py --dry-run --enable-voice --dashboard`.
Open the full token-bearing dashboard URL printed by the daemon. Select
**Explain sorter** for a read-only rehearsal, read the pending request, then
blink to approve. Next select **Improve tests** to demonstrate actual demo
file edits, final result and observed changed-file names. Verify tests separately
in a terminal; the UI does not claim to execute tests. Start/stop recording also
works from the dashboard or the usual bilateral blink. Pause cancels pending
work. Active ACP work is cancelled; in-flight OS input may finish.

The optional 1.5-second pointer-dwell checkbox selects buttons once per entry.
It is off by default and ignores hidden browser pages. Test with the physical
mouse first, then with real gaze injection only on a safe desktop. In dry-run,
gaze does not move the OS pointer. Keep V and preview P / global F8 as backups.
The dashboard link grants access to local task data/control: do not share it.
Task text and results stay in daemon memory until restart, not in new log files.

### Gaze stabilization rehearsal

Stop the daemon before recalibrating. The calibration script now gives one
second settling per target, collects 60 samples with open eyes, and prints a
warning if held-out error exceeds 10% of the smaller screen dimension. Do not
interpret a saved calibration as proof of accurate clicking.

The daemon's new defaults use a 5-sample median, `min_cutoff=0.7`, `beta=0.001`
and an 18-pixel dead zone. Compare the same seat/display/lighting with the
former `--median-window 1 --min-cutoff 1 --beta 0.01 --dead-zone 8` settings.
Use the accuracy protocol for two seeds before deciding the new settings
improve your live accuracy. Stronger smoothing can feel slower and cannot
remove consistent gaze offset or compensate for head movement.

This script uses the isolated `demo/` scratch folder. The hands-free Bob mode
allows edits only there and does not expose shell-command tools. A deliberate
long blink is required to approve each recognized voice request. Do not approve
if the spoken confirmation is not the intended request.

## Before the audience arrives

Complete the checklist at the end of this document and run:

```sh
cd /path/to/Bob-Hackathon
uv sync --locked --all-extras
uv run python scripts/download_model.py
uv run python scripts/voice_demo.py --download-model
uv run python scripts/spike1_calibrate.py --dry-run
```

Calibration opens the camera and display; preflight does not. Confirm the
calibration at the actual demo seat and screen resolution. Install Bob Shell
and verify its authentication in advance. The current Bob installation
guidance requires Node.js 24+ and documents an installer/package-manager path.
Check that `.bob/mcp.json` is loaded by Bob Shell and that the `hands-free`
custom mode is available. Start the daemon in a terminal and leave it running:

```sh
uv run python scripts/run_daemon.py --dry-run --enable-voice
```

Open a second terminal and run:

```sh
uv run python scripts/preflight.py
```

## Timed run (3 minutes)

**0:00–0:30 — Introduce the transformation**

Presenter: “Bob is normally driven by keyboard and mouse. This project adds a
local gaze-and-voice path, while keeping the coding request behind a deliberate
approval gesture.”

Show the daemon and Bob Shell, and point out the `demo/sorter.py` scratch target.

**0:30–1:00 — Verify the daemon and safety setup**

The daemon is already running from preflight. If it was stopped, start it from
the repository root in a terminal:

```sh
uv run python scripts/run_daemon.py --dry-run --enable-voice
```

The dry run suppresses gaze cursor and click injection. Voice-to-Bob still
requires the deliberate-blink approval. Bob Shell 2.0.6 does not support a
`--yolo` option, and this project does not pass one. Leave the daemon running.

**1:00–1:30 — Confirm calibration and activate voice**

Show the existing calibration at the correct resolution. If this demo seat
has not been calibrated, stop the daemon, run the calibration command from the
preflight section, then restart the daemon and rerun preflight.

Presenter: “I’m starting voice listening without touching the keyboard.”
User: deliberately long-blink to enter listening (follow the daemon's spoken
prompt; if voice listening is already active, continue).

**1:30–2:15 — Speak and approve**

User: say clearly, “Bob, add unit tests for demo/sorter.py.”

The daemon transcribes the phrase and speaks a confirmation request. The user
checks that the request is correct, then makes a deliberate long blink to
approve. Do not approve a misheard or unexpected request.

Bob Shell should add tests under `demo/` and speak its short result summary.
Show the resulting file diff in Bob Shell. Do not claim this step worked unless
the audience sees Bob Shell complete the task.

**2:15–3:00 — Explain safety and boundaries**

Presenter: “Short blinks do not approve; pause cancels pending approval.
Cursor-moving and other machine-action MCP tools require `confirm=true`.
Audio and video are not stored by this project. Bob receives the transcript,
and its configured model provider may process that text remotely.”

Show `get_state` in Bob Shell and the documentation links for the demo and
accuracy tests.

## Failure fallback

Voice is push-to-talk, not always-on: `--enable-voice` starts in cursor mode.
Close both eyes for 1.5 to under 3 seconds, then reopen to start recording;
repeat to stop and transcribe. A 3-second closure pauses instead.
For microphone troubleshooting, focus the camera preview and use **V** to
start/stop recording. Wait for `Voice: Microphone recording` before speaking.
The terminal reports transcription, empty capture, and unrecognized speech
without logging transcript content.

To test the microphone independently of gaze or Bob, stop the daemon and run:

```sh
uv run python scripts/voice_demo.py
```

Press Space to record, say a short sentence, then press Space to transcribe.
This standalone test prints the transcript but does not type or invoke Bob.
If recognition fails, check macOS Microphone permission for the launching app
and the selected input's level under System Settings > Sound > Input.
List available devices with `uv run python -m sounddevice`. The daemon accepts
`--audio-device "microphone name"`; the standalone test accepts
`--device "microphone name"`.

If standalone recognition works but the daemon does not recognize commands,
restart it with explicit microphone selection and opt-in transcript diagnostics:

```sh
uv run python scripts/run_daemon.py --dry-run --enable-voice \
  --audio-device "MacBook Pro Microphone" --debug-voice
```

Use **V** in the preview to start, wait for the recording message, say
"Command, reply hello. Do not edit files", and press **V** again only after
finishing. Compare this with blink-controlled capture afterwards. The terminal
reports duration, peak, and RMS levels; a very short capture suggests premature
stop, and peak below 0.001 is rejected by the transcriber's silence guard.
Nonempty audio can still produce no speech through recognition/VAD filtering.
Do not lower thresholds or treat dictation as a command without evidence.

`--debug-voice` prints recognized text to the terminal, which may be retained
in scrollback. It is off by default; use harmless phrases and disable it after
diagnosis. No new audio/video file logging is added. `--dry-run` suppresses
cursor injection, not dictation typing or approved Bob tasks.

With `--debug-voice`, recording also prints a heartbeat every two seconds:
received audio duration and recent peak level, or a warning if no samples arrive.
This is an input-level monitor, not live speech-to-text. Recognized text appears
after recording stops, before dictation typing starts. Look for these stages:

1. `V received in camera preview` confirms the preview received the key.
   V typed in the terminal does not control the preview.
2. `Recording: ... received; recent peak ...` confirms samples are arriving.
   Speak and check that the recent peak rises.
3. Press V again with the preview focused. `Stop received` confirms the voice
   worker started closing capture; `Transcribing locally` follows once it closes.
4. `Voice transcript (command/dictation)` shows what recognition produced.
   Dictation is typed into the focused app, not sent to Bob. Do not focus a
   terminal or another sensitive text field during a dictation test.

The app does not automatically stop when you finish speaking. While the
heartbeat says `Still waiting for stop`, stop using V or the listening-toggle
blink rather than waiting for a transcript.

### Gesture priority while approving Bob

If V works but blinking does not, restart the daemon with both `--debug-voice`
and `--debug-blink`. Blink diagnostics print eye scores, uninterrupted bilateral
closure time, the last completed closure duration, detected gesture and mode
at most twice per second for steady state, immediately on state/gesture changes.
No images are saved. With no pending approval and the daemon not paused:

1. Keep your face facing the camera. Both eye scores must reach the configured
   close threshold (default 0.50), then fall to or below the open threshold (0.30).
2. Close both eyes for about 2 seconds, then reopen. Expect
   `detected=very_long_blink; mode=listening` and the microphone recording message.
3. `long_blink` means the measured closure was under 1.5 seconds.
   `pause_tracking` / `mode=paused` means it reached 3 seconds; press P to resume.
4. `no face` or `frame gap >0.5s reset the gesture` means tracking was interrupted;
   the partial gesture is deliberately discarded rather than guessed.
5. If the scores never reach 0.50 or never reopen at or below 0.30, collect the
   open/closed score readings before adjusting `--blink-close-score` and
   `--blink-open-score`. Do not lower thresholds blindly; they also gate approval.

The 0.50/0.30 defaults reflect the presenter's successful live recording-toggle
test after 0.65/0.40 missed sustained closures. They are not a universal
calibration; validate natural-blink rejection, approval and pause for each user.

If terminal output reports speech playback failure after Bob runs, inspect
the file changes before retrying: failed narration does not undo Bob's work.
The voice bridge limits narration to 400 characters / 60 words at 200 words
per minute, with a 30-second playback timeout. It reports a successful Bob
Shell exit separately from narration failure; an exit alone does not prove
the requested edits are correct. Run the generated tests to verify them.

Dry-run cursor movements are silent; clicks remain visible. The voice bridge
uses Bob Shell's `--format json`, displays the final `Bob result:` and reported
tool-call count, and speaks only the final message rather than the full CLI
transcript. CLI errors (including cost/turn-limit events) are failures even
if a later result says success. Final messages and CLI diagnostics can contain
private task text in terminal scrollback, independently of `--debug-voice`.
Zero tool calls means no tool-based edits occurred. Nonzero calls can be reads
or failed attempts, so always inspect the requested files.

If Bob replies without creating files, retry with an explicit request such as
“Command, use your file-editing tools to create demo/test_sorter.py with pytest
tests for demo/sorter.py. Use absolute file paths when the editing tool requires them. Do not
just describe the tests. If blocked, explain the exact tool error.”
The custom mode permits only demo edits; do not bypass it with unrestricted
mode or global auto-approval. Capture the `Bob result:` and diagnostics if the
edit remains blocked.

Bob Shell's editing tools require absolute paths, and its mode restriction
matches those paths without converting them to workspace-relative paths.
The demo mode therefore allows both `demo/...` and the exact absolute prefix
`/Users/sunayhegde/Bob-Hackathon/demo/...`. If moving or cloning the repository
elsewhere, update that exact prefix in `.bob/custom_modes.yaml` (escaping regex
metacharacters), rather than allowing arbitrary absolute paths ending in `demo/`.
Traversal, hidden paths, models, and secret directories remain excluded.

Normally a 1.5-to-under-3-second bilateral closure toggles recording. After
transcription, wait for `Voice: Awaiting approval` and the `APPROVE BOB` banner.
While approval is pending, a 0.45-to-under-3-second bilateral closure followed
by reopening approves the command instead of starting recording again.
Approval needs detected eye scores but does not require gaze coordinates or
calibration. Natural blinks under 0.45 seconds never approve. Holding both
eyes closed for 3 seconds pauses and cancels the pending request.

Cursor movement and dwell clicks are suppressed while awaiting approval.
This deliberately accepts the listening-length blink as approval in that
state; do not close your eyes deliberately unless you intend to approve.
Long involuntary closures remain a risk and need live per-user validation.

1. If voice dictation is unavailable, use dwell to select a visible
   `get_state` action in the MCP tool UI; do not improvise a destructive action.
2. If Bob Shell is unavailable, show the daemon's MCP `get_state` response and
   the fake-Bob test result. Say clearly that real Bob execution is unverified.
3. If calibration or gaze input fails, use the documented dwell fallback for
   the demo controls; do not enable click injection.
4. If the live demo cannot proceed, play a pre-recorded clip captured with
   explicit consent and labelled as a recording. Do not describe it as a live
   run.

## Pre-flight checklist

- [ ] Camera permission granted to the app launching the daemon.
- [ ] Microphone permission granted; local voice dependencies import.
- [ ] Accessibility permission granted only if testing cursor/keyboard injection.
- [ ] Input Monitoring permission granted if using global F8 pause.
- [ ] Calibration is present and matches the demo screen size and seat.
- [ ] Face model exists at `models/face_landmarker.task`.
- [ ] Daemon starts and the Unix socket is active with mode `0600`.
- [ ] Bob Shell is installed, authenticated, and on `PATH`.
- [ ] Bob Shell has loaded the hands-free MCP server and custom mode.
- [ ] Voice model assets are downloaded and available before the demo.
- [ ] `uv run python scripts/preflight.py` reports all checks PASS.
- [ ] Demo scope is `demo/`; inspect the recognized request before deliberate-blink approval.
