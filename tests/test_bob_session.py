import base64
import json
import os
import sys
from threading import Event
from unittest.mock import Mock, call

import numpy as np
import pytest

from eyecontrol.daemon.activity import TaskActivity
from eyecontrol.daemon.core import DaemonCore
from eyecontrol.daemon.screen_context import ScreenContext
from eyecontrol.daemon.service import DaemonService
from eyecontrol.voice.acp import BobSessionRunner
from eyecontrol.voice.bob import BobCommandError, BobVoiceController
from eyecontrol.voice.router import local_tracking_command
from mcp_server import server
from mcp_server.client import DaemonClient


def fake_acp(tmp_path, monkeypatch, behavior="complete"):
    executable = tmp_path / "bob"
    capture = tmp_path / "requests.jsonl"
    monkeypatch.setenv("ACP_CAPTURE", str(capture))
    monkeypatch.setenv("ACP_BEHAVIOR", behavior)
    executable.write_text(
        f"#!{sys.executable}\n"
        + r"""
import json, os, sys, time
assert sys.argv[1:] == ["acp", "--auto-approve", "--trust"]
assert os.getcwd() == os.path.dirname(os.environ["ACP_CAPTURE"])
turn = 0
for line in sys.stdin:
    request = json.loads(line)
    with open(os.environ["ACP_CAPTURE"], "a") as out:
        out.write(line)
    method = request.get("method")
    if not method:
        continue
    if method == "initialize":
        result = {"agentCapabilities":{"promptCapabilities":{"image":True}}}
    elif method == "session/new":
        assert request["params"]["cwd"] == os.getcwd()
        assert request["params"]["_meta"]["bob/mode"] == "hands-free"
        if os.environ["ACP_BEHAVIOR"] == "unknown-mode":
            error = {"code":-32602,"message":"Unknown mode: hands-free"}
            print(json.dumps({"jsonrpc":"2.0","id":request["id"],"error":error}), flush=True)
            continue
        result = {"sessionId":"our-own-new-task"}
    elif method == "session/cancel":
        continue
    elif method == "session/prompt":
        turn += 1
        behavior = os.environ["ACP_BEHAVIOR"]
        if behavior == "timeout":
            time.sleep(10)
        if behavior == "error":
            error = {"code":-32000,"message":"provider unavailable"}
            print(json.dumps({"jsonrpc":"2.0","id":request["id"],"error":error}), flush=True)
            continue
        if behavior == "permission":
            print(json.dumps({"jsonrpc":"2.0","id":"permission-1",
                              "method":"session/request_permission","params":{"options":[
                              {"kind":"reject_once","optionId":"no"},
                              {"kind":"allow_once","optionId":"yes"}]}}), flush=True)
            permission = json.loads(sys.stdin.readline())
            assert permission["result"]["outcome"]["optionId"] == "yes"
        incomplete = behavior == "incomplete" or (behavior == "retry" and turn == 1)
        text = ("Work remains. [TASK_INCOMPLETE]" if incomplete
                else "Verified result. [TASK_COMPLETE]")
        if behavior == "no-marker":
            text = "Unverified response"
        print(json.dumps({"jsonrpc":"2.0","method":"session/update","params":{
            "sessionId":"our-own-new-task","update":{"sessionUpdate":"agent_message_chunk",
            "content":{"type":"text","text":text}}}}), flush=True)
        result = {"stopReason":"max_tokens" if behavior == "limit" else "end_turn"}
    else:
        raise AssertionError(method)
    print(json.dumps({"jsonrpc":"2.0","id":request["id"],"result":result}), flush=True)
"""
    )
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    return capture


def runner_for(tmp_path, **kwargs):
    return BobSessionRunner(
        tmp_path,
        screen_context=ScreenContext(capture=lambda: b"fake jpeg"),
        can_continue=lambda: True,
        speak=Mock(),
        **kwargs,
    )


def test_session_persists_with_inline_images_and_continues_incomplete_work(tmp_path, monkeypatch):
    capture = fake_acp(tmp_path, monkeypatch, "retry")
    runner = runner_for(tmp_path)
    try:
        assert runner.run("Teach me") == "Verified result."
        assert runner.run("Explain the previous lesson") == "Verified result."
        assert runner.session_id == "our-own-new-task"
        messages = [json.loads(line) for line in capture.read_text().splitlines()]
        assert sum(item["method"] == "session/new" for item in messages) == 1
        prompts = [item["params"] for item in messages if item["method"] == "session/prompt"]
        assert len(prompts) == 3
        assert {item["sessionId"] for item in prompts} == {"our-own-new-task"}
        assert prompts[0]["prompt"][1] == {
            "type": "image",
            "data": base64.b64encode(b"fake jpeg").decode(),
            "mimeType": "image/jpeg",
        }
        assert "Continue the original task" in prompts[1]["prompt"][0]["text"]
        runner._speak.assert_called_with("Verified result.")
    finally:
        runner.close()
    assert runner._process is None


@pytest.mark.parametrize(
    "behavior,match",
    [
        ("incomplete", "after 3 attempts"),
        ("timeout", "timed out"),
        ("error", "provider unavailable"),
        ("limit", "max_tokens"),
        ("no-marker", "no completion status"),
    ],
)
def test_failed_sessions_are_bounded_and_not_claimed_complete(
    tmp_path, monkeypatch, behavior, match
):
    capture = fake_acp(tmp_path, monkeypatch, behavior)
    runner = runner_for(tmp_path, timeout=1 if behavior == "timeout" else 3)
    with pytest.raises(BobCommandError, match=match):
        runner.run("Do work")
    runner._speak.assert_not_called()
    assert runner._process is None
    if behavior == "incomplete":
        requests = [json.loads(line) for line in capture.read_text().splitlines()]
        assert sum(item["method"] == "session/prompt" for item in requests) == 3


def test_permission_requests_are_answered_without_user_prompt(tmp_path, monkeypatch):
    fake_acp(tmp_path, monkeypatch, "permission")
    runner = runner_for(tmp_path)
    try:
        assert runner.run("Do the authorized work") == "Verified result."
    finally:
        runner.close()


def test_unknown_workspace_mode_never_falls_back_to_agent(tmp_path, monkeypatch):
    capture = fake_acp(tmp_path, monkeypatch, "unknown-mode")
    runner = runner_for(tmp_path)
    with pytest.raises(BobCommandError, match="Unknown mode: hands-free"):
        runner.run("Do work")
    requests = [json.loads(line) for line in capture.read_text().splitlines()]
    assert [item["method"] for item in requests] == ["initialize", "session/new"]
    assert runner._process is None
    runner._speak.assert_not_called()


def test_screen_context_persists_latest_frame_but_stops_capturing_after_task():
    capture = Mock(return_value=b"frame")
    context = ScreenContext(capture)
    with context.active():
        first = context.snapshot()
        context.refresh()
        assert context.snapshot()["captured"] >= first["captured"]
    count = capture.call_count
    assert context.snapshot()["image"] == base64.b64encode(b"frame").decode()
    assert capture.call_count == count
    context.allowed = lambda: False
    with pytest.raises(ValueError, match="paused"):
        context.snapshot()


def test_screen_context_refreshes_periodically(monkeypatch):
    context = ScreenContext(Mock(return_value=b"frame"))
    wait = Mock(side_effect=[False, True])
    monkeypatch.setattr(context._stop, "wait", wait)
    context._work()
    assert wait.call_args_list == [call(2), call(2)]
    context._capture.assert_called_once()


def test_screen_capture_errors_do_not_start_bob(tmp_path, monkeypatch):
    capture = fake_acp(tmp_path, monkeypatch)
    context = ScreenContext(Mock(side_effect=RuntimeError("permission denied")))
    runner = BobSessionRunner(tmp_path, screen_context=context, can_continue=lambda: True)
    with pytest.raises(BobCommandError, match="permission denied"):
        runner.run("Do work")
    assert not capture.exists()


def test_paused_session_is_cancelled_and_closed(tmp_path, monkeypatch):
    fake_acp(tmp_path, monkeypatch)
    allowed = iter([True, False])
    runner = BobSessionRunner(
        tmp_path,
        screen_context=ScreenContext(capture=lambda: b"frame"),
        can_continue=lambda: next(allowed, False),
        speak=Mock(),
    )
    with pytest.raises(BobCommandError, match="cancelled"):
        runner.run("Do work")
    assert runner._process is None


def test_screen_context_mcp_returns_actual_image_without_worker(tmp_path, monkeypatch):
    context = ScreenContext(capture=lambda: b"frame")
    context.refresh()
    service = DaemonService(DaemonCore(1000, 800), Mock(), screen_context=context)
    client = Mock()
    client.call.side_effect = service.request
    monkeypatch.setattr(server, "daemon_client", client)
    content = server.screen_context()
    assert content[1].type == "image"
    assert content[1].data == base64.b64encode(b"frame").decode()
    service.request("pause", {})
    with pytest.raises(ValueError, match="paused"):
        service.request("screen_context", {})


def test_screen_response_limit_handles_realistic_image_size():
    data = b"x" * 800_000
    connection = Mock()
    chunks = iter([data[index : index + 4096] for index in range(0, len(data), 4096)] + [b"\n"])
    connection.recv.side_effect = lambda size: next(chunks)
    assert DaemonClient._read_response(connection) == data


@pytest.mark.parametrize(
    "phrase,state",
    [
        ("toggle on", True),
        ("Bob, toggle off.", False),
        ("Command toggle tracking on!", True),
        ("turn tracking off", False),
    ],
)
def test_exact_toggle_commands_set_state_without_flipping(phrase, state):
    core = DaemonCore(1000, 800, tracking_mode="head")
    command = local_tracking_command(phrase)
    assert command is not None
    core.tracking_control(command, 1)
    generation = core.generation
    core.tracking_control(command, 2)
    assert core.gaze_enabled is state
    assert core.generation == generation


@pytest.mark.parametrize(
    "phrase",
    [
        "toggle",
        "toggle it",
        "don't toggle off",
        "please explain toggle on",
        "toggle on and off",
        "Bob, don't turn tracking off",
    ],
)
def test_ambiguous_toggle_phrases_do_not_change_tracking(phrase):
    assert local_tracking_command(phrase) is None


@pytest.mark.parametrize("degrees", [-15, 15])
def test_mirrored_landmarker_yaw_is_not_reversed_again(degrees):
    from eyecontrol.tracking.face_landmarker import FaceLandmarker

    landmarker = FaceLandmarker.__new__(FaceLandmarker)
    matrix = np.eye(4)
    angle = np.deg2rad(degrees)
    matrix[:3, :3] = [
        [np.cos(angle), 0, np.sin(angle)],
        [0, 1, 0],
        [-np.sin(angle), 0, np.cos(angle)],
    ]
    landmarker._landmarker = Mock()
    landmarker._landmarker.detect_for_video.return_value = Mock(
        face_landmarks=[[Mock(x=0.1, y=0.2, z=0.3)]],
        face_blendshapes=[],
        facial_transformation_matrixes=[matrix],
    )
    result = landmarker.process(np.zeros((8, 8, 3), dtype=np.uint8), 1)
    assert result.head_rotation == pytest.approx((degrees, 0))


def test_failed_capture_does_not_return_stale_successful_frame():
    capture = Mock(side_effect=[b"frame", OSError("permission lost")])
    context = ScreenContext(capture)
    context.refresh()
    with pytest.raises(ValueError, match="permission lost"):
        context.refresh()
    with pytest.raises(ValueError, match="permission lost"):
        context.snapshot()


def test_error_narration_keeps_input_blocked():
    activity = TaskActivity()
    runner = Mock()
    runner.run.side_effect = BobCommandError("provider unavailable")

    def speak(text):
        assert activity.busy()
        assert activity.snapshot()["stage"] == "speaking"

    voice = BobVoiceController(
        audio=Mock(),
        transcriber=Mock(),
        typer=Mock(),
        runner=runner,
        speak=speak,
        activity=activity,
    )
    voice.request_command("Command do work")
    assert activity.snapshot()["stage"] == "error"


def test_background_bob_does_not_block_daemon_action_worker():
    started, release = Event(), Event()
    runner = Mock()
    runner.run.side_effect = lambda *args, **kwargs: (started.set(), release.wait(3))
    voice = BobVoiceController(
        audio=Mock(),
        transcriber=Mock(),
        typer=Mock(),
        runner=runner,
        speak=Mock(),
        activity=TaskActivity(),
        background_tasks=True,
    )
    service = DaemonService(DaemonCore(1000, 800), Mock(), voice)
    service.start()
    try:
        service.queue_command("Command do work")
        assert started.wait(1)
        assert service.request("click", {}) is True
        assert not voice.has_pending_command()
    finally:
        release.set()
        service.close()
        voice.close()
