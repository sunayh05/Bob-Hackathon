import json
import socket
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from typing import Any

import pytest

from eyecontrol.daemon.core import DaemonCore
from eyecontrol.daemon.service import DaemonService
from eyecontrol.daemon.socket_server import MAX_REQUEST_BYTES, SocketServer


class FakeCursor:
    def __init__(self) -> None:
        self.calls: list[tuple[object, ...]] = []

    def move_to(self, x: int, y: int) -> None:
        self.calls.append(("move_to", x, y))

    def click(self) -> None:
        self.calls.append(("click",))

    def right_click(self) -> None:
        self.calls.append(("right_click",))

    def scroll(self, dy: int) -> None:
        self.calls.append(("scroll", dy))


class FakeVoice:
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    def start(self) -> None:
        self.calls.append(("start",))

    def stop(self) -> None:
        self.calls.append(("stop",))

    def type_text(self, text: str) -> None:
        self.calls.append(("type_text", text))


@pytest.fixture
def running() -> Iterator[tuple[Path, DaemonService, FakeCursor, FakeVoice]]:
    cursor, voice = FakeCursor(), FakeVoice()
    service = DaemonService(DaemonCore(1000, 800), cursor, voice)
    service.start()
    with TemporaryDirectory(prefix="bob-", dir="/tmp") as directory:
        path = Path(directory) / "bob.sock"
        try:
            with SocketServer(service, path):
                yield path, service, cursor, voice
        finally:
            service.close()
        assert not path.exists()


def rpc(path: Path, method: str, **params: Any) -> dict[str, Any]:
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(3)
        client.connect(str(path))
        client.sendall((json.dumps({"id": 1, "method": method, "params": params}) + "\n").encode())
        with client.makefile("rb") as stream:
            return json.loads(stream.readline())


def test_all_contract_methods(running: tuple[Path, DaemonService, FakeCursor, FakeVoice]) -> None:
    path, _, cursor, voice = running
    assert path.stat().st_mode & 0o777 == 0o600
    assert rpc(path, "get_state") == {
        "id": 1,
        "result": {
            "mode": "cursor",
            "paused": False,
            "calibrated": False,
            "gaze": None,
            "dwell_seconds": 1.0,
        },
    }
    for method, params in [
        ("move_to", {"x": 12, "y": 34}),
        ("click", {}),
        ("right_click", {}),
        ("scroll", {"dy": -3}),
    ]:
        assert rpc(path, method, **params) == {"id": 1, "result": True}
    assert cursor.calls == [("move_to", 12, 34), ("click",), ("right_click",), ("scroll", -3)]
    assert rpc(path, "start_listening")["result"] is True
    assert rpc(path, "get_state")["result"]["mode"] == "listening"
    assert "error" in rpc(path, "click")
    assert rpc(path, "type_text", text="hello")["result"] is True
    assert rpc(path, "stop_listening")["result"] is True
    assert voice.calls == [("start",), ("type_text", "hello"), ("stop",)]
    assert rpc(path, "pause")["result"] is True
    assert rpc(path, "get_state")["result"]["paused"] is True
    assert "error" in rpc(path, "click")
    assert "error" in rpc(path, "type_text", text="blocked")
    assert "error" in rpc(path, "start_listening")
    assert rpc(path, "resume")["result"] is True
    assert rpc(path, "set_dwell_time", seconds=2.5)["result"] is True
    assert rpc(path, "get_state")["result"]["dwell_seconds"] == 2.5


@pytest.mark.parametrize(
    ("method", "params"),
    [
        ("unknown", {}),
        ("click", {"oops": 1}),
        ("move_to", {"x": -1, "y": 2}),
        ("move_to", {"x": True, "y": 2}),
        ("move_to", {"x": float("nan"), "y": 2}),
        ("scroll", {"dy": 1.5}),
        ("scroll", {"dy": 1001}),
        ("type_text", {"text": 12}),
        ("set_dwell_time", {"seconds": 0}),
    ],
)
def test_validation(
    running: tuple[Path, DaemonService, FakeCursor, FakeVoice], method: str, params: dict[str, Any]
) -> None:
    assert "error" in rpc(running[0], method, **params)


def test_bad_json_and_multiple_lines(
    running: tuple[Path, DaemonService, FakeCursor, FakeVoice],
) -> None:
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(3)
        client.connect(str(running[0]))
        client.sendall(b'not json\n{"id":2,"method":"get_state","params":{}}\n')
        with client.makefile("rb") as stream:
            assert "error" in json.loads(stream.readline())
            assert json.loads(stream.readline())["id"] == 2


def test_size_limit(running: tuple[Path, DaemonService, FakeCursor, FakeVoice]) -> None:
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(3)
        client.connect(str(running[0]))
        client.sendall(b"a" * (MAX_REQUEST_BYTES + 1))
        assert "error" in json.loads(client.recv(1024))


def test_existing_path_not_removed(tmp_path: Path) -> None:
    path = tmp_path / "existing"
    path.write_text("leave alone")
    service = DaemonService(DaemonCore(1000, 800), FakeCursor())
    with pytest.raises(FileExistsError):
        SocketServer(service, path)
    assert path.read_text() == "leave alone"


def test_fractional_move_stays_inside_screen(
    running: tuple[Path, DaemonService, FakeCursor, FakeVoice],
) -> None:
    path, _, cursor, _ = running
    assert rpc(path, "move_to", x=999.9, y=799.9)["result"] is True
    assert cursor.calls == [("move_to", 999, 799)]


def test_slow_backend_does_not_block_camera_or_pause() -> None:
    entered, release = Event(), Event()

    class SlowCursor(FakeCursor):
        def move_to(self, x: int, y: int) -> None:
            entered.set()
            release.wait(3)
            super().move_to(x, y)

    cursor = SlowCursor()
    service = DaemonService(DaemonCore(1000, 800, calibrated=True), cursor)
    service.start()
    try:
        now = monotonic()
        service.frame((100, 100), (0, 0), now)
        service.frame((100, 100), (0, 0), now + 0.1)
        assert entered.wait(1)
        started = monotonic()
        service.frame((200, 200), (0, 0), now + 0.2)
        service.request("pause", {})
        assert monotonic() - started < 0.2
        assert service.snapshot()["paused"] is True
    finally:
        release.set()
        service.close()


def test_failed_backend_pauses_and_reports_error() -> None:
    class FailingCursor(FakeCursor):
        def click(self) -> None:
            raise RuntimeError("injection unavailable")

    service = DaemonService(DaemonCore(1000, 800), FailingCursor())
    service.start()
    try:
        with pytest.raises(ValueError, match="injection unavailable"):
            service.request("click", {})
        assert service.snapshot()["paused"]
    finally:
        service.close()
