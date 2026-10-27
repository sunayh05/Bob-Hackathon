# Bob made this

Hands-Free Bob lets you control your Mac and send coding requests with head
gestures and voice.

## Run it

Requires macOS, Python 3.12, `uv`, Bob Shell configured on your machine, a webcam,
and a microphone. From the repository root:

```sh
uv sync --locked --extra voice
uv run python scripts/download_model.py
uv run python scripts/voice_demo.py --download-model
uv run python scripts/run_daemon.py --dry-run --enable-voice --dashboard
```

Grant Camera and Microphone access when prompted. Screen Recording is needed to
include screen context in Bob tasks. Open the dashboard URL printed in the
terminal. Hold a blink for 1.5 to under 3 seconds, then reopen your eyes to start
recording; repeat to stop and send your request. Press **V** in the camera
preview as an alternative.

`--dry-run` disables OS cursor movement and clicks; it does not sandbox Bob
tasks or prevent MCP actions. Hide private windows before sending a task.
Remove `--dry-run` only after checking the safety controls and granting any
required Accessibility or Input Monitoring permissions.

More controls and troubleshooting: [docs/COMMANDS.md](docs/COMMANDS.md) and
[docs/DEMO.md](docs/DEMO.md).
