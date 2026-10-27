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
from eyecontrol.daemon.motion import MotionConfig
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

    def switch_app(self) -> None:
        self.calls.append(("switch_app",))


class FakeVoice:
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.confirmed = Event()
        self.confirm_result = False
        self.cancelled = 0
        self.listening_cancelled = Event()

    def start(self) -> None:
        self.calls.append(("start",))

    def stop(self) -> None:
        self.calls.append(("stop",))

    def type_text(self, text: str) -> None:
        self.calls.append(("type_text", text))

    def confirm_bob_command(self) -> bool:
        self.calls.append(("confirm_bob",))
        self.confirmed.set()
        return self.confirm_result

    def cancel_pending(self) -> None:
        self.cancelled += 1

    def cancel_listening(self) -> None:
        self.calls.append(("cancel_listening",))
        self.listening_cancelled.set()

    def has_pending_command(self) -> bool:
        return False

    def request_command(self, text: str) -> None:
        self.calls.append(("request_command", text))


def test_blink_starts_and_stops_microphone_without_key_or_gaze() -> None:
    class RecordingVoice(FakeVoice):
        def __init__(self) -> None:
            super().__init__()
            self.started = Event()
            self.stopped = Event()

        def start(self) -> None:
            super().start()
            self.started.set()

        def stop(self) -> None:
            super().stop()
            self.stopped.set()

    voice = RecordingVoice()
    service = DaemonService(DaemonCore(1000, 800), FakeCursor(), voice)
    service.start()

    def blink(now: float) -> float:
        service.frame(None, (0, 0), now)
        for index in range(20):
            service.frame(None, (0.9, 0.9), now + 0.01 + index / 10)
        service.frame(None, (0, 0), now + 2.01)
        return now + 2.01

    try:
        now = blink(monotonic())
        assert voice.started.wait(1)
        assert service.snapshot()["mode"] == "listening"
        blink(now + 0.1)
        assert voice.stopped.wait(1)
        assert service.snapshot()["mode"] == "cursor"
        assert voice.calls == [("start",), ("stop",)]
    finally:
        service.close()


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
            "pause_reason": "",
            "calibrated": False,
            "gaze": None,
            "dwell_seconds": 1.0,
            "gaze_enabled": True,
            "last_command": "Ready",
            "dry_run": False,
            "tracking_mode": "gaze",
            "tracking_enabled": True,
            "head_ready": False,
            "mouth_open": False,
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


def test_deliberate_blink_checks_pending_command_before_click() -> None:
    cursor, voice = FakeCursor(), FakeVoice()
    voice.confirm_result = True
    core = DaemonCore(
        1000,
        800,
        calibrated=True,
        motion=MotionConfig(pre_blink_seconds=0),
    )
    service = DaemonService(core, cursor, voice)
    service.start()
    try:
        now = monotonic()
        service.frame((100, 100), (0, 0), now)
        service.frame((100, 100), (0.9, 0.9), now + 0.1)
        service.frame((100, 100), (0.9, 0.9), now + 0.4)
        service.frame((100, 100), (0, 0), now + 0.6)
        assert voice.confirmed.wait(1)
        assert voice.calls == [("confirm_bob",)]
        assert ("click",) not in cursor.calls
    finally:
        service.close()


def test_long_listening_blink_approves_pending_command_without_gaze() -> None:
    class PendingVoice(FakeVoice):
        def has_pending_command(self) -> bool:
            return not self.confirmed.is_set()

    voice = PendingVoice()
    voice.confirm_result = True
    cursor = FakeCursor()
    service = DaemonService(DaemonCore(1000, 800), cursor, voice)
    service.start()
    try:
        now = monotonic()
        service.frame(None, (0, 0), now)
        for index in range(20):
            service.frame(None, (0.9, 0.9), now + 0.1 + index / 10)
        service.frame(None, (0, 0), now + 2.1)
        assert voice.confirmed.wait(1)
        assert service.snapshot()["mode"] == "cursor"
        assert ("start",) not in voice.calls
        assert cursor.calls == []
    finally:
        service.close()


def test_pause_cancels_pending_bob_approval() -> None:
    cursor, voice = FakeCursor(), FakeVoice()
    service = DaemonService(DaemonCore(1000, 800), cursor, voice)
    service.start()
    try:
        service.request("pause", {})
        assert voice.cancelled == 1
        assert service.snapshot()["paused"] is True
    finally:
        service.close()


def test_pause_during_approval_cannot_fall_through_to_click() -> None:
    class PauseOnConfirmVoice(FakeVoice):
        service: DaemonService

        def confirm_bob_command(self) -> bool:
            self.confirmed.set()
            self.service.request("pause", {})
            return False

    cursor, voice = FakeCursor(), PauseOnConfirmVoice()
    core = DaemonCore(
        1000,
        800,
        calibrated=True,
        motion=MotionConfig(pre_blink_seconds=0),
    )
    service = DaemonService(core, cursor, voice)
    voice.service = service
    service.start()
    now = monotonic()
    service.frame((100, 100), (0, 0), now)
    service.frame((100, 100), (0.9, 0.9), now + 0.1)
    service.frame((100, 100), (0.9, 0.9), now + 0.4)
    service.frame((100, 100), (0, 0), now + 0.6)
    try:
        assert voice.confirmed.wait(1)
    finally:
        service.close()
    assert ("click",) not in cursor.calls


def test_pause_discards_listening_audio_instead_of_transcribing() -> None:
    cursor, voice = FakeCursor(), FakeVoice()
    service = DaemonService(DaemonCore(1000, 800), cursor, voice)
    service.start()
    try:
        assert service.request("start_listening", {}) is True
        assert service.request("pause", {}) is True
        assert voice.listening_cancelled.wait(1)
        assert ("start",) in voice.calls
        assert ("cancel_listening",) in voice.calls
        assert ("stop",) not in voice.calls
    finally:
        service.close()


def test_listening_toggle_does_not_block_preview_during_transcription() -> None:
    entered, release = Event(), Event()

    class SlowVoice(FakeVoice):
        def stop(self) -> None:
            entered.set()
            release.wait(3)
            super().stop()

    voice = SlowVoice()
    service = DaemonService(DaemonCore(1000, 800), FakeCursor(), voice)
    service.start()
    try:
        service.request("start_listening", {})
        service.toggle_listening()
        assert entered.wait(1)
        assert service.snapshot()["mode"] == "cursor"
        service.request("pause", {})
        with pytest.raises(ValueError, match="paused"):
            service.toggle_listening()
    finally:
        release.set()
        service.close()


def test_listening_toggle_starts_voice_mode() -> None:
    service = DaemonService(DaemonCore(1000, 800), FakeCursor(), FakeVoice())
    service.toggle_listening()
    assert service.snapshot()["mode"] == "listening"
    service.toggle_listening()
    assert service.snapshot()["mode"] == "cursor"


def test_natural_blink_does_not_request_bob_approval() -> None:
    cursor, voice = FakeCursor(), FakeVoice()
    core = DaemonCore(
        1000,
        800,
        calibrated=True,
        motion=MotionConfig(pre_blink_seconds=0),
    )
    service = DaemonService(core, cursor, voice)
    service.start()
    try:
        service.frame((100, 100), (0, 0), 1.0)
        service.frame((100, 100), (0.9, 0.9), 1.1)
        service.frame((100, 100), (0.9, 0.9), 1.2)
        service.frame((100, 100), (0, 0), 1.3)
        assert not voice.confirmed.is_set()
    finally:
        service.close()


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
