import sys
from unittest.mock import Mock

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from mcp_server import navigation, server


def state(monkeypatch, **fields):
    client = Mock()
    client.call.return_value = {"mode": "cursor", "paused": False, **fields}
    monkeypatch.setattr(server, "daemon_client", client)
    # Status writes return a boolean, unlike get_state.
    client.call.side_effect = lambda method, params=None: (
        {"mode": "cursor", "paused": False, **fields} if method == "get_state" else True
    )
    return client


def test_app_and_search_use_argument_lists_without_shell(monkeypatch) -> None:
    run = Mock()
    monkeypatch.setattr(navigation.subprocess, "run", run)
    navigation.open_target(navigation.app_arguments("Visual Studio Code"))
    assert run.call_args.args[0] == ["open", "-a", "Visual Studio Code"]
    assert run.call_args.kwargs["shell"] is False
    arguments = navigation.google_arguments("python & pytest")
    assert arguments == ["https://www.google.com/search?q=python+%26+pytest"]
    for invalid in ("", "-a", "Safari\nTerminal"):
        with pytest.raises(ToolError):
            navigation.app_arguments(invalid)


def test_navigation_confirmation_pause_and_dry_run(monkeypatch) -> None:
    state(monkeypatch)
    opening, shortcut = Mock(), Mock()
    monkeypatch.setattr(navigation, "open_target", opening)
    monkeypatch.setattr(navigation, "shortcut", shortcut)
    with pytest.raises(ToolError):
        server.open_app("Safari", False)
    state(monkeypatch, paused=True)
    with pytest.raises(ToolError):
        server.search_google("hello", True)
    state(monkeypatch, dry_run=True)
    assert "Dry run" in server.open_app("Safari", True)
    assert "Dry run" in server.search_google("hello", True)
    assert "Dry run" in server.navigate("next_tab", True)
    opening.assert_not_called()
    shortcut.assert_not_called()
    state(monkeypatch)
    server.open_app("Safari", True)
    server.navigate("next_tab", True)
    opening.assert_called_once_with(["-a", "Safari"])
    shortcut.assert_called_once_with("next_tab")
    with pytest.raises(ToolError):
        server.navigate("arbitrary shell", True)


def test_screenshot_is_explicit_and_returns_image_without_file(monkeypatch) -> None:
    state(monkeypatch)
    capture = Mock(return_value=b"fake png")
    monkeypatch.setattr(navigation, "screenshot_png", capture)
    with pytest.raises(ToolError):
        server.screenshot(False)
    capture.assert_not_called()
    result = server.screenshot(True)
    assert result.data == b"fake png"
    capture.assert_called_once_with()


def test_screenshot_encodes_png_in_memory(monkeypatch) -> None:
    image = Mock()
    image.save.side_effect = lambda stream, format: stream.write(b"PNG bytes")
    gui = Mock()
    gui.screenshot.return_value = image
    monkeypatch.setitem(sys.modules, "pyautogui", gui)
    assert navigation.screenshot_png() == b"PNG bytes"
    image.thumbnail.assert_called_once_with((1440, 900))
    assert image.save.call_args.kwargs == {"format": "PNG"}
