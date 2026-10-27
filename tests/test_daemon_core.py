import pytest

from eyecontrol.actions.blink import Gesture
from eyecontrol.daemon.core import Action, DaemonCore, Mode, StateMachine
from eyecontrol.daemon.motion import DwellClick, GazeMotion, MotionConfig


def test_modes_and_reserved_gestures() -> None:
    machine = StateMachine()
    assert machine.gesture(Gesture.BLINK) == ()
    assert machine.gesture(Gesture.WINK_LEFT) == (Action("click"),)
    assert machine.gesture(Gesture.LONG_BLINK) == (Action("click"),)
    assert machine.gesture(Gesture.WINK_RIGHT) == (Action("click"),)
    assert machine.gesture(Gesture.VERY_LONG_BLINK) == (Action("start_listening"),)
    assert machine.gesture(Gesture.LONG_BLINK) == ()
    assert machine.gesture(Gesture.PAUSE_TRACKING) == (Action("stop_listening"),)
    assert machine.mode == Mode.PAUSED
    assert machine.gesture(Gesture.VERY_LONG_BLINK) == ()
    machine.transition("resume")
    assert machine.mode == Mode.CURSOR


def test_listening_toggle_and_idempotent_transitions() -> None:
    machine = StateMachine()
    machine.transition("start_listening")
    assert machine.transition("start_listening") == ()
    assert machine.gesture(Gesture.VERY_LONG_BLINK) == (Action("stop_listening"),)
    assert machine.transition("stop_listening") == ()


@pytest.mark.parametrize("duration", [0.2, 0.6, 2.0, 3.2])
@pytest.mark.parametrize("calibrated", [False, True])
def test_pending_approval_owns_blink_instead_of_listening_or_gaze(
    duration: float, calibrated: bool
) -> None:
    core = DaemonCore(1000, 800, calibrated=calibrated)
    core.frame(None, (0, 0), 0, approval_pending=True)
    actions: list[Action] = []
    steps = round(duration * 100)
    for index in range(steps):
        actions.extend(core.frame(None, (0.9, 0.9), 0.1 + index / 100, approval_pending=True))
    actions.extend(core.frame(None, (0, 0), 0.1 + duration, approval_pending=True))
    if duration < 0.45:
        assert actions == []
        assert core.machine.mode == Mode.CURSOR
    elif duration < 3:
        assert actions == [Action("confirm_bob")]
        assert core.machine.mode == Mode.CURSOR
    else:
        assert all(action.method != "confirm_bob" for action in actions)
        assert core.machine.mode == Mode.PAUSED


def test_pending_approval_suppresses_dwell_and_cursor_actions() -> None:
    core = DaemonCore(1000, 800, calibrated=True)
    for index in range(30):
        assert core.frame((100, 100), (0, 0), index / 10, approval_pending=True) == ()


def test_busy_bob_suppresses_cursor_and_recording_but_allows_pause() -> None:
    core = DaemonCore(1000, 800, calibrated=True)
    for index in range(21):
        assert core.frame((100, 100), (0.9, 0.9), index / 10, task_busy=True) == ()
    assert core.frame((100, 100), (0, 0), 2.1, task_busy=True) == ()
    assert core.machine.mode == Mode.CURSOR
    for index in range(32):
        core.frame((100, 100), (0.9, 0.9), 2.2 + index / 10, task_busy=True)
    assert core.machine.mode == Mode.PAUSED


def test_steady_gaze_rejects_spike_and_meets_jitter_and_response_bounds() -> None:
    motion = GazeMotion(
        1000,
        800,
        MotionConfig(
            pre_blink_seconds=0,
            median_window=5,
            min_cutoff=0.7,
            beta=0.001,
            dead_zone=18,
        ),
    )
    points = []
    for index in range(90):
        raw = (900, 700) if index == 40 else (500 + (25 if index % 2 else -25), 400)
        point = motion.update(raw, 0, 0, index / 30)
        assert point is not None
        if index > 15:
            points.append(point[0])
    assert max(points) - min(points) <= 25
    assert max(abs(value - 500) for value in points) <= 30
    for index in range(90, 135):
        point = motion.update((800, 600), 0, 0, index / 30)
    assert point is not None
    assert abs(point[0] - 800) < 30 and abs(point[1] - 600) < 30


def test_dwell_progress_cooldown_and_leaving_required() -> None:
    dwell = DwellClick(seconds=1, cooldown=0.8)
    assert not dwell.update((100, 100), 0)
    assert not dwell.update((101, 100), 0.5)
    assert dwell.progress == pytest.approx(0.5)
    assert dwell.update((100, 100), 1)
    assert not dwell.update((100, 100), 1.1)
    assert not dwell.update((100, 100), 5)
    assert not dwell.update((100, 100), 6)
    assert not dwell.update((200, 200), 6.1)
    assert dwell.update((200, 200), 7.2)


def test_dwell_reset_and_suppression() -> None:
    dwell = DwellClick()
    dwell.update((100, 100), 0)
    dwell.suppress(0.9)
    assert not dwell.update((100, 100), 1)
    assert dwell.progress == 0
    assert not dwell.update(None, 3)


def test_preblink_buffer_discards_iris_jump_and_freezes_through_recovery() -> None:
    motion = GazeMotion(1000, 800, MotionConfig(pre_blink_seconds=0.08))
    assert motion.update((100, 100), 0, 0, 0) is None
    assert motion.update((100, 100), 0, 0, 0.1) == (100, 100)
    assert motion.update((900, 700), 0.1, 0.1, 0.12) == (100, 100)
    assert motion.update((950, 750), 0.8, 0.1, 0.15) == (100, 100)
    assert motion.update((950, 750), 0.8, 0.8, 0.5) == (100, 100)
    assert motion.update((100, 100), 0, 0, 0.6) == (100, 100)
    assert motion.frozen
    motion.update((100, 100), 0, 0, 0.8)
    assert motion.update((100, 100), 0, 0, 0.9) == (100, 100)
    assert not motion.frozen
    assert motion.update(None, 0, 0, 1) is None


def test_dead_zone_snapping_and_edges() -> None:
    config = MotionConfig(pre_blink_seconds=0, dead_zone=10)
    motion = GazeMotion(1000, 800, config)
    assert motion.update((100, 100), 0, 0, 0) == (100, 100)
    assert motion.update((105, 103), 0, 0, 0.1) == (100, 100)
    snap = GazeMotion(
        1000, 800, MotionConfig(pre_blink_seconds=0, targets=((200, 200),), snap_radius=30)
    )
    assert snap.update((210, 215), 0, 0, 0) == (200, 200)
    edge = GazeMotion(1000, 800, MotionConfig(pre_blink_seconds=0, edge_margin=15))
    assert edge.update((10, 790), 0, 0, 0) == (0, 799)


def test_missing_calibration_and_face_loss_refuse_gaze_actions() -> None:
    core = DaemonCore(1000, 800)
    assert core.frame((100, 100), (0, 0), 0) == ()
    assert core.state()["calibrated"] is False
    assert core.state()["gaze"] is None
    core.calibrated = True
    core.frame((100, 100), (0, 0), 0.1)
    assert core.frame(None, None, 0.2) == ()
    assert core.state()["gaze"] is None


def test_blink_click_uses_stable_position_and_excludes_dwell() -> None:
    core = DaemonCore(
        1000, 800, calibrated=True, motion=MotionConfig(pre_blink_seconds=0), dwell_seconds=0.5
    )
    core.frame((100, 100), (0, 0), 0)
    core.frame((900, 700), (0.9, 0.9), 0.1)
    core.frame((900, 700), (0.9, 0.9), 0.4)
    actions = core.frame((800, 700), (0, 0), 0.6)
    assert actions == (Action("move_to", (100, 100)), Action("confirm_bob"))
    assert core.dwell.progress == 0
    assert core.frame((100, 100), (0, 0), 0.7) == ()


def test_pause_blocks_gaze_and_stale_blink_after_tracking_gap() -> None:
    core = DaemonCore(1000, 800, calibrated=True)
    core.frame((100, 100), (0.9, 0.9), 0)
    assert core.frame((100, 100), (0, 0), 1) == ()
    core.transition("pause", 1.1)
    assert core.frame((100, 100), (0, 0), 1.2) == ()
    assert core.state()["paused"] is True


def test_pause_resume_discards_partial_blink() -> None:
    core = DaemonCore(1000, 800, calibrated=True, motion=MotionConfig(pre_blink_seconds=0))
    core.frame((100, 100), (0, 0), 0)
    core.frame((100, 100), (0.9, 0.9), 0.1)
    core.transition("pause", 0.2)
    core.transition("resume", 0.5)
    actions = core.frame((100, 100), (0, 0), 0.55)
    assert all(action.method != "click" for action in actions)
