from math import cos, radians, sin
from unittest.mock import Mock

import numpy as np
import pytest

from eyecontrol.actions.head_pointer import (
    HeadPointer,
    HeadPointerConfig,
    MouthClick,
    rotation_angles,
)
from eyecontrol.daemon.activity import TaskActivity
from eyecontrol.daemon.core import DaemonCore
from eyecontrol.daemon.service import DaemonService
from eyecontrol.daemon.status_panel import panel_content
from eyecontrol.voice.bob import BobVoiceController
from eyecontrol.voice.router import IntentRouter, local_tracking_command


def prime(pointer: HeadPointer) -> None:
    for index in range(13):
        pointer.update((0, 0), index / 10, (500, 400))
    assert pointer.neutral == (0, 0)


def test_rotation_excludes_translation_and_scale() -> None:
    angle = radians(15)
    matrix = np.eye(4)
    matrix[:3, :3] = 2 * np.asarray(
        [[cos(angle), 0, sin(angle)], [0, 1, 0], [-sin(angle), 0, cos(angle)]]
    )
    matrix[:3, 3] = [100, 200, -900]
    assert rotation_angles(matrix) == pytest.approx((15, 0))
    matrix[:3, :3] = [[1, 0, 0], [0, cos(angle), -sin(angle)], [0, sin(angle), cos(angle)]]
    assert rotation_angles(matrix) == pytest.approx((0, 15))


@pytest.mark.parametrize(
    "pose,axis,direction",
    [
        ((12, 0), 0, 1),
        ((-12, 0), 0, -1),
        ((0, 12), 1, 1),
        ((0, -12), 1, -1),
    ],
)
def test_rotation_steers_cursor_with_bounded_speed(pose, axis, direction) -> None:
    pointer = HeadPointer(1000, 800)
    prime(pointer)
    before = pointer.position
    for index in range(13, 23):
        pointer.update(pose, index / 10, (500, 400))
    assert before is not None and pointer.position is not None
    assert (pointer.position[axis] - before[axis]) * direction > 100
    assert 0 <= pointer.position[0] <= 999 and 0 <= pointer.position[1] <= 799
    for index in range(23, 45):
        pointer.update((0, 0), index / 10, (500, 400))
    stopped = pointer.position
    for index in range(45, 55):
        pointer.update((0, 0), index / 10, (500, 400))
    assert pointer.position == stopped


def test_neutral_jitter_and_tracking_loss_never_move() -> None:
    pointer = HeadPointer(1000, 800)
    prime(pointer)
    for index in range(13, 25):
        assert pointer.update(((-1) ** index, 1), index / 10, (500, 400)) == (500, 400)
    assert pointer.update(None, 2.5, (500, 400)) is None
    assert pointer.update((15, 0), 2.6, (500, 400)) is None
    assert pointer.neutral is None
    assert pointer.update((15, 0), 4, (500, 400)) is None


@pytest.mark.parametrize("duration,click", [(0.2, False), (0.6, True), (2, False)])
def test_mouth_requires_deliberate_release_and_closed_rearm(duration, click) -> None:
    mouth = MouthClick()
    mouth.update(0.1, 0)
    mouth.update(0.1, 0.5)
    assert not mouth.update(0.8, 0.6)
    assert mouth.open
    assert mouth.update(0.1, 0.6 + duration) == click
    assert not mouth.update(0.1, 0.7 + duration)
    assert not mouth.update(0.8, 0.8 + duration)
    assert not mouth.update(0.1, 1.4 + duration)


def head_core() -> DaemonCore:
    core = DaemonCore(1000, 800, tracking_mode="head")
    for index in range(20):
        core.frame(
            None,
            (0.1, 0.1),
            index / 10,
            head_pose=(0, 0),
            mouth_score=0.1,
            cursor_position=(500, 400),
        )
    assert core.pointer.neutral == (0, 0)
    return core


def test_head_needs_no_eye_calibration_and_mouth_freezes_then_clicks_once() -> None:
    core = head_core()
    assert not core.calibrated
    for index in range(20, 26):
        assert (
            core.frame(
                None,
                (0.1, 0.1),
                index / 10,
                head_pose=(15, 0),
                mouth_score=0.8,
                cursor_position=(500, 400),
            )
            == ()
        )
    actions = core.frame(
        None, (0.1, 0.1), 2.6, head_pose=(15, 0), mouth_score=0.1, cursor_position=(500, 400)
    )
    assert [action.method for action in actions] == ["click"]
    assert core.pointer.position == (500, 400)


@pytest.mark.parametrize("blocked", ["approval_pending", "task_busy"])
def test_head_and_mouth_blocked_by_approval_and_processing(blocked) -> None:
    core = head_core()
    for index in range(20, 27):
        actions = core.frame(
            None,
            (0.1, 0.1),
            index / 10,
            head_pose=(15, 0),
            mouth_score=0.8 if index < 26 else 0.1,
            cursor_position=(500, 400),
            **{blocked: True},
        )
        assert actions == ()
    if blocked == "task_busy":
        assert core.pointer.neutral is None
    else:
        assert core.pointer.position == (500, 400)


def test_tracking_off_does_not_disable_blink_recording_or_resume_pause() -> None:
    core = head_core()
    core.tracking_control("tracking off", 2)
    for index in range(21, 41):
        assert (
            core.frame(
                None,
                (0.8, 0.8),
                index / 10,
                head_pose=(15, 0),
                mouth_score=0.8,
                cursor_position=(500, 400),
            )
            == ()
        )
    actions = core.frame(
        None, (0.1, 0.1), 4.1, head_pose=(15, 0), mouth_score=0.1, cursor_position=(500, 400)
    )
    assert [action.method for action in actions] == ["start_listening"]
    core.transition("pause", 4.2)
    core.tracking_control("tracking on", 4.3)
    assert core.state()["paused"]


@pytest.mark.parametrize(
    "phrase,expected",
    [
        ("Tracking off.", "tracking off"),
        ("Bob, tracking on!", "tracking on"),
        ("Command recenter tracking", "recenter tracking"),
        ("tracking office", None),
        ("please explain tracking off", None),
    ],
)
def test_local_tracking_commands_are_exact(phrase, expected) -> None:
    assert local_tracking_command(phrase) == expected


@pytest.mark.parametrize("phrase", ["tracking on", "tracking off", "recenter tracking"])
def test_spoken_tracking_command_never_calls_bob_or_types(phrase) -> None:
    audio, transcriber, typer, runner, callback = (Mock() for _ in range(5))
    audio.stop.return_value = np.ones(16000, dtype=np.float32) * 0.1
    transcriber.transcribe.return_value = phrase
    activity = TaskActivity()
    voice = BobVoiceController(
        audio=audio,
        transcriber=transcriber,
        typer=typer,
        runner=runner,
        speak=Mock(),
        activity=activity,
        on_tracking_command=callback,
    )
    assert IntentRouter().classify(phrase) == "command"
    voice.start()
    voice.stop()
    callback.assert_called_once_with(phrase)
    typer.type_text.assert_not_called()
    runner.run.assert_not_called()
    assert not voice.has_pending_command()
    assert activity.snapshot()["stage"] == "ready"


def test_service_tracking_off_invalidates_queued_moves() -> None:
    core = head_core()
    service = DaemonService(core, Mock())
    generation = core.generation
    service.tracking_control("tracking off")
    assert not service.snapshot()["tracking_enabled"]
    assert core.generation > generation
    service.tracking_control("recenter tracking")
    assert core.pointer.neutral is None
    assert not core.gaze_enabled


def test_head_steers_through_ordinary_eye_score_jitter() -> None:
    core = head_core()
    for index in range(20, 25):
        actions = core.frame(
            None,
            (0.35, 0.4),
            index / 10,
            head_pose=(15, 0),
            mouth_score=0.1,
            cursor_position=(500, 400),
        )
        assert [action.method for action in actions] == ["move_to"]
    assert core.pointer.position[0] > 500
    assert (
        core.frame(
            None,
            (0.6, 0.6),
            2.5,
            head_pose=(15, 0),
            mouth_score=0.1,
            cursor_position=(500, 400),
        )
        == ()
    )
    assert (
        core.frame(
            None,
            (0.4, 0.4),
            2.6,
            head_pose=(15, 0),
            mouth_score=0.1,
            cursor_position=(500, 400),
        )
        == ()
    )
    assert (
        core.frame(
            None,
            (0.2, 0.2),
            2.7,
            head_pose=(15, 0),
            mouth_score=0.1,
            cursor_position=(500, 400),
        )[0].method
        == "move_to"
    )


def test_pause_reason_exposed_and_cleared_on_resume() -> None:
    core = head_core()
    service = DaemonService(core, Mock())
    service.toggle_pause("Global F8 hotkey")
    assert service.snapshot()["pause_reason"] == "Global F8 hotkey"
    assert service.snapshot()["paused"]
    assert "Global F8" in panel_content(service.snapshot(), {})["hint"]
    service.last_error = "Previous backend fault"
    service.toggle_pause("Global F8 hotkey")
    assert not service.snapshot()["paused"]
    assert service.snapshot()["pause_reason"] == ""
    assert service.snapshot()["last_error"] is None


def test_partial_eye_reopening_does_not_pause_or_start_recording() -> None:
    core = head_core()
    for index in range(20, 60):
        scores = (0.7, 0.7) if index < 38 else (0.1, 0.7)
        core.frame(
            None,
            scores,
            index / 10,
            head_pose=(0, 0),
            mouth_score=0.1,
            cursor_position=(500, 400),
        )
    core.frame(
        None,
        (0.1, 0.1),
        6,
        head_pose=(0, 0),
        mouth_score=0.1,
        cursor_position=(500, 400),
    )
    assert core.state()["mode"] == "cursor"
    assert core.state()["pause_reason"] == ""


def test_deliberate_bilateral_pause_explains_its_trigger() -> None:
    core = head_core()
    for index in range(20, 52):
        core.frame(
            None,
            (0.7, 0.7),
            index / 10,
            head_pose=(0, 0),
            mouth_score=0.1,
            cursor_position=(500, 400),
        )
    assert core.state()["paused"]
    assert core.state()["pause_reason"] == "Both eyes confidently closed for 3s"


def test_rpc_resume_clears_pause_reason_and_previous_fault() -> None:
    service = DaemonService(head_core(), Mock())
    service.request("pause", {})
    assert service.snapshot()["pause_reason"] == "Pause requested by dashboard or MCP"
    service.last_error = "Old fault"
    service.request("resume", {})
    assert not service.snapshot()["paused"]
    assert service.snapshot()["pause_reason"] == ""
    assert service.snapshot()["last_error"] is None


@pytest.mark.parametrize("mode", ["pause", "start_listening"])
def test_head_mouth_are_suppressed_in_paused_and_recording_modes(mode) -> None:
    core = head_core()
    core.transition(mode, 2)
    for index in range(21, 29):
        assert (
            core.frame(
                None,
                (0.1, 0.1),
                index / 10,
                head_pose=(20, 0),
                mouth_score=0.8 if index < 27 else 0.1,
                cursor_position=(500, 400),
            )
            == ()
        )


def test_partial_mouth_gesture_is_discarded_after_face_loss() -> None:
    core = head_core()
    core.frame(None, (0.1, 0.1), 2, head_pose=(0, 0), mouth_score=0.8, cursor_position=(500, 400))
    assert core.frame(None, None, 2.2) == ()
    for index in range(23, 40):
        actions = core.frame(
            None,
            (0.1, 0.1),
            index / 10,
            head_pose=(0, 0),
            mouth_score=0.1,
            cursor_position=(500, 400),
        )
        assert all(action.method != "click" for action in actions)


def test_winks_and_short_bilateral_blinks_no_longer_click_in_head_mode() -> None:
    for eyes in ((0.8, 0.1), (0.1, 0.8), (0.8, 0.8)):
        core = head_core()
        core.frame(None, eyes, 2, head_pose=(0, 0), mouth_score=0.1, cursor_position=(500, 400))
        actions = core.frame(
            None, (0.1, 0.1), 2.6, head_pose=(0, 0), mouth_score=0.1, cursor_position=(500, 400)
        )
        assert all(
            action.method not in ("click", "confirm_bob", "switch_app") for action in actions
        )


def test_hud_prioritizes_safety_and_does_not_claim_approval() -> None:
    state = {"tracking_enabled": True, "tracking_mode": "head", "head_ready": True}
    task = {"message": "Working", "transcript": "x" * 1000, "result": "y" * 1000}
    content = panel_content(state, task)
    assert content["title"] == "Ready when you are"
    assert len(content["transcript"]) == 320 and len(content["result"]) == 360
    state["approval_pending"] = True
    assert panel_content(state, task)["title"] == "Your approval"
    state["paused"] = True
    assert panel_content(state, task)["title"] == "Paused"


def test_invalid_head_config_is_rejected() -> None:
    with pytest.raises(ValueError):
        HeadPointerConfig(speed=float("nan"))
