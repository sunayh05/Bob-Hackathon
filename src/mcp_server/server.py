"""stdio MCP tools backed by the Hands-Free Bob daemon."""

import math
import subprocess

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from .client import DaemonClient, DaemonError

MAX_TEXT_LENGTH = 1000
MAX_SCROLL_DELTA = 1000
MIN_DWELL_SECONDS = 0.2
MAX_DWELL_SECONDS = 10.0
SPEECH_TIMEOUT_SECONDS = 30

mcp = FastMCP(
    "Hands-Free Bob",
    instructions=(
        "Control the local Hands-Free Bob daemon. Actions that can affect the active "
        "application require confirm=true. Use get_state to check status."
    ),
)
daemon_client = DaemonClient()


def _daemon_call(method: str, params: dict[str, object] | None = None) -> object:
    try:
        return daemon_client.call(method, params)
    except DaemonError as error:
        raise ToolError(str(error)) from error


def _daemon_action(method: str, params: dict[str, object] | None = None) -> bool:
    result = _daemon_call(method, params)
    if not isinstance(result, bool):
        raise ToolError(f"The daemon returned an invalid result for {method}.")
    return result


def _screen_size() -> tuple[int, int]:
    import pyautogui

    size = pyautogui.size()
    width, height = int(size.width), int(size.height)
    if width < 1 or height < 1:
        raise ToolError("The screen dimensions could not be determined.")
    return width, height


def _require_confirmation(confirm: bool, action: str) -> None:
    if not confirm:
        raise ToolError(f"{action} was not performed; call again with confirm=true.")


def _validate_text(text: str, action: str) -> None:
    if len(text) > MAX_TEXT_LENGTH:
        raise ToolError(f"{action} is limited to {MAX_TEXT_LENGTH} characters.")


@mcp.tool()
def get_state() -> dict[str, object]:
    """Get the daemon's current mode, paused/calibrated status, gaze and dwell time."""
    result = _daemon_call("get_state")
    if not isinstance(result, dict):
        raise ToolError("The daemon returned an invalid state response.")
    return result


@mcp.tool()
def move_to(x: int, y: int, confirm: bool) -> bool:
    """Move the cursor to screen coordinates; requires explicit confirm=true."""
    _require_confirmation(confirm, "Cursor movement")
    if type(x) is not int or type(y) is not int:
        raise ToolError("Cursor coordinates must be integers.")
    width, height = _screen_size()
    clamped_x = min(max(x, 0), width - 1)
    clamped_y = min(max(y, 0), height - 1)
    return _daemon_action("move_to", {"x": clamped_x, "y": clamped_y})


@mcp.tool()
def click(confirm: bool) -> bool:
    """Click at the current cursor position; requires explicit confirm=true."""
    _require_confirmation(confirm, "Click")
    return _daemon_action("click")


@mcp.tool()
def right_click(confirm: bool) -> bool:
    """Right-click at the current cursor position; requires explicit confirm=true."""
    _require_confirmation(confirm, "Right-click")
    return _daemon_action("right_click")


@mcp.tool()
def scroll(dy: int, confirm: bool) -> bool:
    """Scroll vertically by dy units; requires explicit confirm=true."""
    _require_confirmation(confirm, "Scrolling")
    if type(dy) is not int or not -MAX_SCROLL_DELTA <= dy <= MAX_SCROLL_DELTA:
        raise ToolError(
            f"Scroll delta must be an integer between {-MAX_SCROLL_DELTA} and {MAX_SCROLL_DELTA}."
        )
    return _daemon_action("scroll", {"dy": dy})


@mcp.tool()
def type_text(text: str, confirm: bool) -> bool:
    """Type text into the focused field, up to 1000 characters; requires confirm=true."""
    _require_confirmation(confirm, "Typing")
    _validate_text(text, "Typed text")
    return _daemon_action("type_text", {"text": text})


@mcp.tool()
def start_listening() -> bool:
    """Start the daemon's voice-listening mode."""
    return _daemon_action("start_listening")


@mcp.tool()
def stop_listening() -> bool:
    """Stop the daemon's voice-listening mode."""
    return _daemon_action("stop_listening")


@mcp.tool()
def pause() -> bool:
    """Pause cursor and voice actions in the daemon."""
    return _daemon_action("pause")


@mcp.tool()
def resume() -> bool:
    """Resume cursor actions after the daemon has been paused."""
    return _daemon_action("resume")


@mcp.tool()
def set_dwell_time(seconds: float) -> bool:
    """Set dwell-click duration between 0.2 and 10 seconds."""
    if (
        isinstance(seconds, bool)
        or not math.isfinite(seconds)
        or not MIN_DWELL_SECONDS <= seconds <= MAX_DWELL_SECONDS
    ):
        raise ToolError(
            f"Dwell time must be between {MIN_DWELL_SECONDS:g} and {MAX_DWELL_SECONDS:g} seconds."
        )
    return _daemon_action("set_dwell_time", {"seconds": seconds})


@mcp.tool()
def speak(text: str) -> str:
    """Speak text aloud using the macOS say command, up to 1000 characters."""
    _validate_text(text, "Spoken text")
    try:
        subprocess.run(
            ["say", text],
            check=True,
            capture_output=True,
            text=True,
            timeout=SPEECH_TIMEOUT_SECONDS,
        )
    except FileNotFoundError as error:
        raise ToolError("The macOS `say` command was not found.") from error
    except subprocess.TimeoutExpired as error:
        raise ToolError("macOS speech playback timed out after 30 seconds.") from error
    except subprocess.CalledProcessError as error:
        stderr = error.stderr
        message = stderr.strip() if isinstance(stderr, str) and stderr.strip() else str(error)
        raise ToolError(f"macOS speech failed: {message}") from error
    return "Speech completed."
