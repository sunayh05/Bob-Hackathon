# Bob made this

Hands-Free Bob lets you control your Mac and send coding requests with head
gestures and voice.

## Problem

Millions of people find it hard or impossible to use a keyboard and mouse.
Causes include motor impairments, repetitive strain injuries (RSI), arthritis,
paralysis and tremors. AI coding assistants like Bob depend on typed prompts,
mouse navigation and clicking, which shuts these users out of AI-assisted
software development.

Current accessibility tools fall short in three ways:

- **Expensive hardware.** They often need specialized devices, such as dedicated
  eye trackers.
- **One input type.** They usually handle only voice or only gaze, not a
  combined workflow.
- **No AI agent integration.** They help operate the computer, but not delegate
  work to Bob.

## Solution

Hands-Free Bob lets users control their computer and give Bob coding tasks with
only a **standard webcam and microphone**. No special hardware is needed.

| Capability | How it works |
|---|---|
| **Head and face control** | MediaPipe face tracking and a short calibration map head rotation to the cursor. Deliberate blinks, mouth clicks and dwell detection replace mouse clicks. |
| **Voice input** | The user starts and stops recording with a gesture. Offline speech recognition (`tiny.en`) transcribes locally. A local intent router treats speech as dictation, typed into the focused field, or as a command for Bob, such as "Bob, add unit tests for sorter.py." |
| **Bob as an agent** | Commands go to Bob through a persistent ACP session. Bob sees the screen through the `screen_context` MCP tool. Our MCP server gives Bob machine controls: opening apps, searching, navigating, clicking, scrolling, typing, screenshots and speaking. Bob can finish multi-step tasks for a user who can't use their hands. |
| **Safe by design** | Machine-affecting MCP tools require `confirm=true` and validate their inputs. A custom `hands-free` Bob mode limits file edits to `demo/` and has no shell-command tool. Every Bob task has a timeout. Pause any time with F8 or by closing your eyes for 3 seconds. |
| **Spoken feedback** | Bob's result is read back aloud, so the user doesn't need to read the screen. |

### Key benefits

- **Accessible:** work and code with Bob without typing or using a mouse.
- **Low cost:** runs on a laptop webcam and microphone.
- **Private:** camera frames and audio are processed locally and not written to
  disk. Only the text request goes to Bob.
- **Extensible:** the MCP tools, custom mode and skills show how Bob's
  capabilities can be extended for accessibility.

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
