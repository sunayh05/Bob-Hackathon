# Bob Usage Log

## Scope and attribution

This integration work was performed in VS Code using the Copilot SDK, not
inside Bob IDE or Bob Shell. Bob Shell 2.0.6 was installed later and its CLI
help was inspected; no live Bob task, Bob MCP discovery, or Bob-issued tool
call is claimed.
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
  <repo> --mode hands-free --format pretty -- <prompt>` form. It preserves the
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
- Bob itself did not run or write code in this repository during the session.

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
- The live camera, microphone, Accessibility and Input Monitoring permissions,
  real Bob task, Bob MCP discovery, and accuracy remain unverified. See
  [DEMO.md](./DEMO.md) for a manual script.

## What Bob extension points this project uses

| Extension point | Repository integration | Bob actually used it here? |
|---|---|---|
| MCP server | `.bob/mcp.json` launches `mcp_server`; daemon socket backend | No; configuration and tools were tested locally only |
| Custom mode | `.bob/custom_modes.yaml` defines `hands-free` | CLI help supports `--mode`; Bob mode loading was not tested |
| Skills | Calibration and setup `SKILL.md` files under `.bob/skills/` | No; host discovery was not tested |
| Hooks | None configured; documentation was unclear | No |
| Bob Shell non-interactive | Approval-gated `bob run` subprocess wrapper | CLI syntax inspected; fake executable tests only, no real task |

## Final validation record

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
