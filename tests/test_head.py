import pytest

from eyecontrol.actions.head import HeadGestureDetector, head_angles
from eyecontrol.daemon.core import DaemonCore, Mode


def prime(detector: HeadGestureDetector) -> None:
    for index in range(12):
        assert detector.update((0, 0), index / 10) is None


@pytest.mark.parametrize("pose,event", [((0, 14), "nod"), ((15, 0), "shake")])
def test_head_requires_return_and_has_cooldown(pose, event) -> None:
    detector = HeadGestureDetector()
    prime(detector)
    assert detector.update(pose, 1.2) is None
    assert detector.update(pose, 1.5) is None
    assert detector.update((0, 0), 1.6) == event
    assert detector.update(pose, 1.7) is None
    assert detector.update((0, 0), 1.9) is None


def test_tracking_loss_and_long_holds_do_not_trigger() -> None:
    detector = HeadGestureDetector()
    prime(detector)
    detector.update((15, 0), 1.2)
    assert detector.update(None, 1.3) is None
    assert detector.update((0, 0), 1.4) is None
    detector.reset()
    prime(detector)
    detector.update((0, 14), 1.2)
    for index in range(1, 21):
        assert detector.update((0, 14), 1.2 + index / 10) is None
    assert detector.update((0, 0), 3.3) is None


def test_head_pose_translation_invariance() -> None:
    points = [[0.0, 0.0, 0.0] for _ in range(478)]
    points[33], points[263], points[1] = [0.2, 0.3, 0], [0.6, 0.3, 0], [0.4, 0.4, 0]
    original = head_angles(points)
    translated = [[x + 0.1, y + 0.1, z] for x, y, z in points]
    assert head_angles(translated) == pytest.approx(original)


def test_nod_toggles_gaze_and_shake_switches_app_without_gaze_calibration() -> None:
    core = DaemonCore(1000, 800)
    for index in range(12):
        core.frame(None, (0.1, 0.1), index / 10, head_pose=(0, 0))
    core.frame(None, (0.1, 0.1), 1.2, head_pose=(0, 14))
    assert core.frame(None, (0.1, 0.1), 1.5, head_pose=(0, 0)) == ()
    assert not core.state()["gaze_enabled"]
    for index in range(16, 37):
        core.frame(None, (0.1, 0.1), index / 10, head_pose=(0, 0))
    core.frame(None, (0.1, 0.1), 3.7, head_pose=(15, 0))
    actions = core.frame(None, (0.1, 0.1), 4.0, head_pose=(0, 0))
    assert [action.method for action in actions] == ["switch_app"]
    assert core.machine.mode == Mode.CURSOR


@pytest.mark.parametrize("blocked", ["approval_pending", "task_busy"])
def test_head_disabled_during_approval_or_processing(blocked) -> None:
    core = DaemonCore(1000, 800)
    for index in range(12):
        core.frame(None, (0.1, 0.1), index / 10, head_pose=(0, 0))
    core.frame(None, (0.1, 0.1), 1.2, head_pose=(0, 14), **{blocked: True})
    core.frame(None, (0.1, 0.1), 1.5, head_pose=(0, 0), **{blocked: True})
    assert core.gaze_enabled


def test_head_disabled_while_paused_or_listening() -> None:
    for mode in ("pause", "start_listening"):
        core = DaemonCore(1000, 800)
        core.transition(mode, 0)
        for index in range(12):
            core.frame(None, (0.1, 0.1), 0.1 + index / 10, head_pose=(0, 0))
        core.frame(None, (0.1, 0.1), 1.3, head_pose=(15, 0))
        assert core.frame(None, (0.1, 0.1), 1.6, head_pose=(0, 0)) == ()
        assert core.gaze_enabled


def test_winks_never_approve_and_gaze_off_never_clicks() -> None:
    for pending, enabled in ((True, True), (False, False)):
        core = DaemonCore(1000, 800, calibrated=True)
        core.gaze_enabled = enabled
        core.frame((100, 100), (0.1, 0.1), 0, approval_pending=pending)
        core.frame((100, 100), (0.8, 0.1), 0.1, approval_pending=pending)
        assert core.frame((100, 100), (0.1, 0.1), 0.4, approval_pending=pending) == ()


@pytest.mark.parametrize("scores", [(0.8, 0.1), (0.1, 0.8)])
def test_either_wink_clicks_at_frozen_gaze(scores) -> None:
    core = DaemonCore(1000, 800, calibrated=True)
    for index in range(5):
        core.frame((100, 100), (0.1, 0.1), index / 10)
    core.frame((900, 700), scores, 0.5)
    core.frame((900, 700), scores, 0.7)
    actions = core.frame((900, 700), (0.1, 0.1), 0.8)
    assert [action.method for action in actions] == ["move_to", "click"]
    assert actions[0].args == (100, 100)
