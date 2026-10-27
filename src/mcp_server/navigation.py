"""Structured macOS navigation; no shell strings or arbitrary script execution."""

import io
import subprocess
from urllib.parse import urlencode

from mcp.server.fastmcp.exceptions import ToolError

SHORTCUTS: dict[str, tuple[str, ...]] = {
    "next_tab": ("ctrl", "tab"),
    "previous_tab": ("ctrl", "shift", "tab"),
    "new_tab": ("command", "t"),
    "close_tab": ("command", "w"),
    "reopen_tab": ("command", "shift", "t"),
    "previous_app": ("command", "tab"),
    "next_window": ("command", "`"),
    "address_bar": ("command", "l"),
    "back": ("command", "["),
    "forward": ("command", "]"),
    "reload": ("command", "r"),
    "find": ("command", "f"),
    "escape": ("esc",),
    "enter": ("enter",),
    "page_down": ("pagedown",),
    "page_up": ("pageup",),
    "show_desktop": ("f11",),
}


def open_target(arguments: list[str]) -> None:
    try:
        subprocess.run(
            ["open", *arguments],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ToolError(f"macOS could not open the requested target: {error}") from error


def app_arguments(name: str) -> list[str]:
    name = name.strip()
    if not name or len(name) > 200 or name.startswith("-") or any(ord(c) < 32 for c in name):
        raise ToolError("App name must be 1-200 printable characters and not an option.")
    return ["-a", name]


def google_arguments(query: str) -> list[str]:
    if not query.strip() or len(query) > 1000:
        raise ToolError("Search query must contain 1-1000 characters.")
    return ["https://www.google.com/search?" + urlencode({"q": query.strip()})]


def shortcut(action: str) -> None:
    if action not in SHORTCUTS:
        raise ToolError(f"Unknown navigation action. Choose from: {', '.join(SHORTCUTS)}")
    try:
        import pyautogui

        pyautogui.hotkey(*SHORTCUTS[action])
    except (OSError, RuntimeError) as error:
        raise ToolError(f"Keyboard navigation failed: {error}") from error


def screenshot_png() -> bytes:
    try:
        import pyautogui

        image = pyautogui.screenshot()
        image.thumbnail((1440, 900))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()
    except (OSError, RuntimeError) as error:
        raise ToolError(f"Screenshot failed; check Screen Recording permission: {error}") from error
