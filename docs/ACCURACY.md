# Accuracy

## Status

**Real gaze accuracy: not measured.** Earlier Spike 0/1 runs reported live eye
and head tracking. That does not establish pixel accuracy, target hit rate, or
the combined daemon's blink-freeze performance. Live camera and permission
behavior for the combined daemon remain unverified.

## Manual Protocol

From the repository root in a logged-in Mac desktop session:

```sh
uv run python scripts/spike1_calibrate.py --dry-run
uv run python scripts/run_daemon.py --accuracy-targets 9 --seed 42
```

Keep the same display size, camera position, seat position, and lighting between
calibration and measurement. Grant Camera access to the launching app in System
Settings > Privacy & Security. Accuracy mode never injects mouse input and uses
the no-op voice adapter. A valid saved calibration is required.

Look at each random target until it changes. Each target allows 1 s settling,
followed by 3 s of measurement. The report contains:

- Mean Euclidean screen error in logical pixels, averaged equally over targets
  that have valid samples, plus each target's sample count and mean error.
- Percentage of targets held within 120 px for at least 400 ms continuously.
  Tracking gaps over 200 ms break a hold; no-tracking targets count as misses.
- Screen size, timestamp, random seed, and stabilization settings.

The measured position is the daemon's delayed, smoothed, dead-zone-filtered gaze;
frozen and missing-tracking frames are excluded. Mean error alone can therefore
hide low coverage: inspect sample counts and the number of sampled targets too.
Targets are independent of the nine fixed calibration points. Default snapping
is disabled. Run several seeds, for example `--seed 43`, and do not report only
the best run. This is a spike evaluation, not a clinical accuracy claim.

Completed runs append results below. Aborted runs do not write numbers. Check
that full-screen target coordinates align with the primary display, especially
on Retina/scaled displays, before interpreting the error as physical pixels.

## Blink Artefact Check

Run `uv run python scripts/run_daemon.py --dry-run`, hold gaze on a known large
target, and perform at least ten natural blinks, ten 450-600 ms blinks, and each
wink. Inspect preview blink/frozen state and logged movement/click positions.
Compare the default `--pre-blink-seconds 0.08` with `--pre-blink-seconds 0`.
Record cursor displacement around closure, false clicks, and whether recovery
feels too slow. Repeat with real injection only after Camera/Accessibility and
global F8 stop behavior have been verified on a safe desktop.

**Blink freeze live outcome: not verified.** Synthetic tests show a buffered iris
jump is discarded and the stable click position is retained through closure and
recovery. Blink close/open defaults are now 0.50/0.30 after the presenter
reported successful recording toggles with these settings; the former
0.65/0.40 missed their sustained closures. This is user-reported live evidence,
not an automated hardware test or a measured false-positive rate. Long 0.45 s;
very long 1.5 s; pause 3 s; wink minimum 0.12 s. Cursor freeze uses 0.45/0.25
hysteresis, 80 ms pre-blink delay, and 150 ms recovery.

## Final software validation

The integration hardening validation passed Ruff lint and formatting, Pyright,
the lock check, and 117 pytest tests on macOS arm64 / Python 3.12.15. These
tests use synthetic inputs and fakes; they are not gaze-accuracy measurements
and do not verify a live camera, microphone, Bob Shell, or macOS input
permissions. No accuracy numbers are claimed from this run.