import asyncio
import json
import os
import shutil
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from typing import Any

import pytest
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.shared.memory import create_connected_server_and_client_session

from mcp_server import server as mcp_server
from mcp_server.client import DaemonClient, DaemonError


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def fake_daemon(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[Path, list[dict[str, Any]]]]:
    temporary_directory = TemporaryDirectory(prefix="hfb-", dir="/tmp")
    socket_path = Path(temporary_directory.name) / "daemon.sock"
    requests: list[dict[str, Any]] = []

    async def handle_connection(
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        try:
            request = json.loads(await reader.readline())
            requests.append(request)
            if request["method"] == "get_state":
                result: object = {
                    "mode": "cursor",
                    "paused": False,
                    "calibrated": True,
                    "gaze": None,
                    "dwell_seconds": 1.0,
                }
            else:
                result = True
            response = {"id": request["id"], "result": result}
            writer.write((json.dumps(response) + "\n").encode())
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    loop = asyncio.new_event_loop()

    def run_loop() -> None:
        asyncio.set_event_loop(loop)
        loop.run_forever()

    thread = Thread(target=run_loop, daemon=True)
    thread.start()
    server_future = asyncio.run_coroutine_threadsafe(
        asyncio.start_unix_server(handle_connection, path=str(socket_path)),
        loop,
    )
    server = server_future.result(timeout=3)
    monkeypatch.setattr(
        mcp_server,
        "daemon_client",
        DaemonClient(socket_path=socket_path, timeout=1.0),
    )
    try:
        yield socket_path, requests
    finally:

        async def close_server() -> None:
            server.close()
            await server.wait_closed()

        asyncio.run_coroutine_threadsafe(close_server(), loop).result(timeout=3)
        loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=3)
        loop.close()
        temporary_directory.cleanup()


@pytest.fixture
async def client_session() -> AsyncIterator[ClientSession]:
    async with create_connected_server_and_client_session(
        mcp_server.mcp,
        raise_exceptions=True,
    ) as session:
        yield session


@pytest.mark.anyio
async def test_learning_tools_are_exposed_and_save_returns_real_note(
    client_session: ClientSession, tmp_path, monkeypatch
) -> None:
    from unittest.mock import Mock

    from eyecontrol.daemon.core import DaemonCore
    from eyecontrol.daemon.notes import NotesStore
    from eyecontrol.daemon.service import DaemonService

    notes = NotesStore(tmp_path / "notes.json")
    service = DaemonService(DaemonCore(1000, 800), Mock(), notes=notes)
    client = Mock()
    client.call.side_effect = service.request
    monkeypatch.setattr(mcp_server, "daemon_client", client)
    tools = await client_session.list_tools()
    assert {"open_website", "read_webpage", "save_note"} <= {tool.name for tool in tools.tools}
    denied = await client_session.call_tool(
        "save_note", {"title": "Lists", "body": "Ordered", "source_url": "", "confirm": False}
    )
    assert denied.isError and not notes.snapshot()
    saved = await client_session.call_tool(
        "save_note", {"title": "Lists", "body": "Ordered", "source_url": "", "confirm": True}
    )
    assert not saved.isError
    assert saved.structuredContent["id"] == notes.snapshot()[0]["id"]


@pytest.mark.anyio
async def test_screen_context_returns_image_over_mcp(client_session, monkeypatch) -> None:
    import base64
    from unittest.mock import Mock

    image = base64.b64encode(b"synthetic jpeg").decode()
    client = Mock()
    client.call.return_value = {"image": image, "captured": 123.0, "mime": "image/jpeg"}
    monkeypatch.setattr(mcp_server, "daemon_client", client)
    result = await client_session.call_tool("screen_context", {})
    assert not result.isError
    assert result.content[1].type == "image"
    assert result.content[1].data == image
    assert result.content[1].mimeType == "image/jpeg"


@pytest.mark.anyio
async def test_every_tool_uses_fake_daemon_and_speak_uses_say(
    fake_daemon: tuple[Path, list[dict[str, Any]]],
    client_session: ClientSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, requests = fake_daemon
    spoken: list[tuple[list[str], dict[str, object]]] = []

    def fake_say(args: list[str], **kwargs: object) -> None:
        spoken.append((args, kwargs))

    monkeypatch.setattr(mcp_server.subprocess, "run", fake_say)
    monkeypatch.setattr(mcp_server, "_screen_size", lambda: (100, 80))

    state = await client_session.call_tool("get_state", {})
    assert state.structuredContent == {
        "mode": "cursor",
        "paused": False,
        "calibrated": True,
        "gaze": None,
        "dwell_seconds": 1.0,
    }
    await client_session.call_tool("move_to", {"x": -3, "y": 200, "confirm": True})
    await client_session.call_tool("click", {"confirm": True})
    await client_session.call_tool("right_click", {"confirm": True})
    await client_session.call_tool("scroll", {"dy": -20, "confirm": True})
    await client_session.call_tool("type_text", {"text": "hello", "confirm": True})
    await client_session.call_tool("start_listening", {})
    await client_session.call_tool("stop_listening", {})
    await client_session.call_tool("pause", {})
    await client_session.call_tool("resume", {})
    await client_session.call_tool("set_dwell_time", {"seconds": 2.5})
    speech = await client_session.call_tool("speak", {"text": "Hello Bob"})

    assert [request["method"] for request in requests] == [
        "get_state",
        "move_to",
        "click",
        "right_click",
        "scroll",
        "type_text",
        "start_listening",
        "stop_listening",
        "pause",
        "resume",
        "set_dwell_time",
    ]
    assert requests[1]["params"] == {"x": 0, "y": 79}
    assert requests[4]["params"] == {"dy": -20}
    assert requests[5]["params"] == {"text": "hello"}
    assert requests[10]["params"] == {"seconds": 2.5}
    assert speech.isError is False
    assert spoken == [
        (
            ["say", "Hello Bob"],
            {
                "check": True,
                "capture_output": True,
                "text": True,
                "timeout": mcp_server.SPEECH_TIMEOUT_SECONDS,
            },
        )
    ]


@pytest.mark.anyio
async def test_confirmations_and_bounds_are_enforced(
    fake_daemon: tuple[Path, list[dict[str, Any]]],
    client_session: ClientSession,
) -> None:
    _, requests = fake_daemon
    denied = await client_session.call_tool("click", {"confirm": False})
    denied_move = await client_session.call_tool("move_to", {"x": 10, "y": 20, "confirm": False})
    denied_scroll = await client_session.call_tool("scroll", {"dy": -1, "confirm": False})
    too_long = await client_session.call_tool(
        "type_text",
        {"text": "x" * (mcp_server.MAX_TEXT_LENGTH + 1), "confirm": True},
    )
    invalid_scroll = await client_session.call_tool(
        "scroll",
        {"dy": mcp_server.MAX_SCROLL_DELTA + 1},
    )
    invalid_dwell = await client_session.call_tool(
        "set_dwell_time",
        {"seconds": mcp_server.MAX_DWELL_SECONDS + 1},
    )
    invalid_speech = await client_session.call_tool(
        "speak",
        {"text": "x" * (mcp_server.MAX_TEXT_LENGTH + 1)},
    )

    assert denied.isError is True
    assert denied_move.isError is True
    assert denied_scroll.isError is True
    assert too_long.isError is True
    assert invalid_scroll.isError is True
    assert invalid_dwell.isError is True
    assert invalid_speech.isError is True
    assert requests == []

    tools = await client_session.list_tools()
    by_name = {tool.name: tool for tool in tools.tools}
    for name in ("move_to", "click", "right_click", "scroll", "type_text"):
        assert "confirm" in by_name[name].inputSchema["required"]


@pytest.mark.anyio
async def test_navigation_tools_and_image_are_available_over_mcp(
    fake_daemon: tuple[Path, list[dict[str, Any]]],
    client_session: ClientSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import Mock

    opening, shortcut = Mock(), Mock()
    monkeypatch.setattr(mcp_server.navigation, "open_target", opening)
    monkeypatch.setattr(mcp_server.navigation, "shortcut", shortcut)
    monkeypatch.setattr(mcp_server.navigation, "screenshot_png", lambda: b"fake png")
    tools = {tool.name: tool for tool in (await client_session.list_tools()).tools}
    for name in ("open_app", "search_google", "navigate", "screenshot"):
        assert "confirm" in tools[name].inputSchema["required"]
        denied = await client_session.call_tool(
            name,
            {
                "confirm": False,
                **(
                    {"name": "Safari"}
                    if name == "open_app"
                    else {"query": "python"}
                    if name == "search_google"
                    else {"action": "next_tab"}
                    if name == "navigate"
                    else {}
                ),
            },
        )
        assert denied.isError
    result = await client_session.call_tool("open_app", {"name": "Safari", "confirm": True})
    assert not result.isError
    opening.assert_called_once_with(["-a", "Safari"])
    result = await client_session.call_tool("navigate", {"action": "next_tab", "confirm": True})
    assert not result.isError
    shortcut.assert_called_once_with("next_tab")
    result = await client_session.call_tool("screenshot", {"confirm": True})
    assert not result.isError
    assert any(content.type == "image" for content in result.content)


@pytest.mark.anyio
async def test_stdio_entrypoint_get_state_against_fake_daemon(
    fake_daemon: tuple[Path, list[dict[str, Any]]],
) -> None:
    socket_path, requests = fake_daemon
    project_root = Path(__file__).parents[1]
    uv = shutil.which("uv")
    assert uv is not None
    parameters = StdioServerParameters(
        command=uv,
        args=["run", "python", "-m", "mcp_server"],
        cwd=str(project_root),
        env={**os.environ, "HANDS_FREE_BOB_SOCKET": str(socket_path)},
    )

    async with stdio_client(parameters) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.call_tool("get_state", {})

    assert result.isError is False
    assert requests == [
        {"id": 1, "method": "get_state", "params": {}},
    ]


def test_config_auto_approves_registered_tools_for_hands_free_session() -> None:
    config_path = Path(__file__).parents[1] / ".bob" / "mcp.json"
    config = json.loads(config_path.read_text())

    allowed = config["mcpServers"]["hands-free-bob"]["alwaysAllow"]
    assert set(allowed) == {
        "get_state",
        "screen_context",
        "open_app",
        "search_google",
        "open_website",
        "read_webpage",
        "save_note",
        "navigate",
        "screenshot",
        "move_to",
        "click",
        "right_click",
        "scroll",
        "type_text",
        "start_listening",
        "stop_listening",
        "pause",
        "resume",
        "set_dwell_time",
        "speak",
    }


def test_missing_daemon_error_instructs_user_to_start_it() -> None:
    with TemporaryDirectory(prefix="hfb-", dir="/tmp") as directory:
        client = DaemonClient(socket_path=Path(directory) / "missing.sock", timeout=0.1)

        with pytest.raises(
            DaemonError,
            match=r"not running.*uv run python scripts/run_daemon.py",
        ):
            client.call("get_state")
