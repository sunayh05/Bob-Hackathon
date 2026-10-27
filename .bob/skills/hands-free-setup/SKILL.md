---
name: hands-free-setup
description: Verify macOS permissions, voice assets, daemon availability, and calibration for Hands-Free Bob.
---

# Hands-free setup

1. Verify Camera access for gaze tracking, Microphone access for voice capture,
   Accessibility access before enabling input injection, and Input Monitoring
   access if the global F8 safety key is needed. These are separate macOS
   permissions; do not claim one grants another.
   Screen Recording is required for automatic screen context on every Bob task.
   Screenshots may reveal sensitive content to Bob's configured provider and task history.
2. Confirm the daemon is running by calling `hands-free-bob` MCP `get_state`.
   Check `paused`, `tracking_mode` and `tracking_enabled`; head mode reports
   `head_ready`, while legacy gaze requires `calibrated`. Do not assume a
   running process is ready.
3. Default head mode needs no eye calibration. Face forward and hold still for
   one second to capture neutral; use local voice “recenter tracking” or preview R
   to reset it. Only legacy `--tracking-mode gaze` requires
   `models/gaze_calibration.json` matching the screen.
4. For voice, check that the voice extra is installed and the offline
   `tiny.en` model is already available. Do not download a model unless the user
   explicitly approves network access.
5. Start the daemon with `--dry-run` first. Keep Bob commands disabled unless
   voice is explicitly enabled. Recognized Bob commands run automatically when
   recording stops; there is no separate blink approval phase.
6. If any check fails, report exactly which permission, process, or asset is
   missing and give a short spoken-friendly next step. Never ask the user to type.
7. See `docs/COMMANDS.md`: default head rotation steers, mouth open/close clicks,
   and local push-to-talk “tracking on/off” controls cursor input. Wink clicks
   and nod/shake shortcuts apply only in legacy gaze mode. None approves Bob;
   Bob tasks use a persistent ACP session with automatic tool permissions and
   bounded continuation, not physical bilateral approval. A floating status panel is
   enabled by default; `--no-status-panel` disables it.
