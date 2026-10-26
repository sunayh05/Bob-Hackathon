import json
from threading import Event
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import pytest

from eyecontrol.daemon.activity import TaskActivity
from eyecontrol.daemon.core import DaemonCore
from eyecontrol.daemon.dashboard import TASKS, DashboardServer
from eyecontrol.daemon.service import DaemonService, NoOpVoiceController


class Cursor:
    def move_to(self, x, y):
        pass

    def click(self):
        pass

    def right_click(self):
        pass

    def scroll(self, dy):
        pass


class Voice(NoOpVoiceController):
    def __init__(self) -> None:
        self.requested = Event()
        self.commands: list[str] = []
        self.confirmations = 0

    def request_command(self, text: str) -> None:
        self.commands.append(text)
        self.requested.set()

    def confirm_bob_command(self) -> bool:
        self.confirmations += 1
        return True


def fetch(url, token="", action=None, origin=None):
    headers = {"X-Dashboard-Token": token}
    if origin is not None:
        headers["Origin"] = origin
    body = None if action is None else json.dumps({"action": action}).encode()
    request = Request(url, data=body, headers=headers)
    with urlopen(request, timeout=3) as response:
        return response.status, response.read(), response.headers


def test_dashboard_controls_require_auth_and_cannot_approve() -> None:
    activity, voice = TaskActivity(), Voice()
    service = DaemonService(DaemonCore(1000, 800), Cursor(), voice, activity=activity)
    service.start()
    try:
        with DashboardServer(service, activity, 0, voice_enabled=True) as dashboard:
            parts = urlsplit(dashboard.url)
            base, token = f"{parts.scheme}://{parts.netloc}", parts.fragment
            status, html, headers = fetch(base + "/")
            assert status == 200 and b"Control desk" in html
            assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
            for url, key, origin in [
                (base + "/api/state", "", None),
                (base + "/api/state", token, "https://example.com"),
            ]:
                with pytest.raises(HTTPError) as error:
                    fetch(url, key, origin=origin)
                assert error.value.code == 403
            _, body, _ = fetch(base + "/api/state", token)
            assert json.loads(body)["daemon"]["mode"] == "cursor"
            for action in ("approve", "execute_command"):
                with pytest.raises(HTTPError) as error:
                    fetch(base + "/api/control", token, action)
                assert error.value.code == 400
            fetch(base + "/api/control", token, "tests")
            assert voice.requested.wait(1)
            assert voice.commands == [TASKS["tests"]]
            assert voice.confirmations == 0
            assert activity.snapshot()["stage"] == "queued"
            with pytest.raises(HTTPError):
                fetch(base + "/api/control", token, "record")
            fetch(base + "/api/control", token, "pause")
            assert service.snapshot()["paused"]
    finally:
        service.close()


def test_dashboard_disabled_voice_and_busy_controls() -> None:
    service = DaemonService(DaemonCore(1000, 800), Cursor())
    activity = TaskActivity()
    with DashboardServer(service, activity, 0) as dashboard:
        parts = urlsplit(dashboard.url)
        base = f"{parts.scheme}://{parts.netloc}"
        with pytest.raises(HTTPError) as error:
            fetch(base + "/api/control", parts.fragment, "tests")
        assert b"--enable-voice" in error.value.read()
        _, body, _ = fetch(base + "/api/state", parts.fragment)
        assert not json.loads(body)["voice_enabled"]


def test_activity_is_bounded_and_reports_busy() -> None:
    activity = TaskActivity()
    for index in range(60):
        activity.update(stage="running", message=str(index))
    assert activity.busy()
    assert len(activity.snapshot()["events"]) == 40
    activity.update(stage="result")
    assert not activity.busy()
