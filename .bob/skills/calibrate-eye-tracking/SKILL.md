---
name: calibrate-eye-tracking
description: Check camera access, the daemon, and saved gaze calibration before using gaze control.
---

# Calibrate eye tracking

1. Check that the launching app has Camera permission in macOS System Settings >
   Privacy & Security > Camera. Do not claim the camera works until the daemon
   has opened it successfully.
2. Check daemon status with the `hands-free-bob` MCP `get_state` tool. If it is
   not running, ask for a gesture-based restart rather than asking the user to type.
3. Check `models/gaze_calibration.json` exists and matches the current primary
   display. Confirm `get_state` reports `calibrated: true`.
4. If calibration is missing or mismatched, explain that gaze control is
   disabled and ask for an explicit spoken/gesture confirmation before starting
   `uv run python scripts/spike1_calibrate.py` in a desktop session.
5. Keep `--dry-run` enabled until camera alignment and the pause controls have
   been checked. Never invent calibration measurements.
