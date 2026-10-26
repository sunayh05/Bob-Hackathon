---
name: hands-free-setup
description: Verify macOS permissions, voice assets, daemon availability, and calibration for Hands-Free Bob.
---

# Hands-free setup

1. Verify Camera access for gaze tracking, Microphone access for voice capture,
   Accessibility access before enabling input injection, and Input Monitoring
   access if the global F8 safety key is needed. These are separate macOS
   permissions; do not claim one grants another.
2. Confirm the daemon is running by calling `hands-free-bob` MCP `get_state`.
   Check `paused` and `calibrated`; do not assume a running process is ready.
3. Check that `models/gaze_calibration.json` exists and matches the current
   screen. Calibration is required for gaze control.
4. For voice, check that the voice extra is installed and the offline
   `tiny.en` model is already available. Do not download a model unless the user
   explicitly approves network access.
5. Start the daemon with `--dry-run` first. Keep Bob commands disabled unless
   voice is explicitly enabled. A recognized Bob command must receive a
   deliberate-blink approval before execution.
6. If any check fails, report exactly which permission, process, or asset is
   missing and give a short spoken-friendly next step. Never ask the user to type.
