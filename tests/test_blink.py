from eyecontrol.actions.blink import BlinkDetector, BlinkThresholds, Gesture


def test_natural_blink_emits_ignored_blink_event() -> None:
    detector = BlinkDetector()
    assert detector.update(0.1, 0.1, 0.0) == ()
    assert detector.update(0.9, 0.92, 0.1) == ()
    assert detector.update(0.9, 0.92, 0.2) == ()
    assert detector.update(0.1, 0.1, 0.25) == (Gesture.BLINK,)


def test_deliberate_blink_emits_long_blink() -> None:
    detector = BlinkDetector(BlinkThresholds(long_blink_seconds=0.45))
    detector.update(0.0, 0.0, 0.0)
    detector.update(0.9, 0.9, 1.0)
    assert detector.update(0.9, 0.9, 1.5) == ()
    assert detector.update(0.0, 0.0, 1.55) == (Gesture.LONG_BLINK,)


def test_left_and_right_winks_emit_separate_events() -> None:
    detector = BlinkDetector()
    detector.update(0.0, 0.0, 0.0)
    detector.update(0.9, 0.0, 0.2)
    assert detector.update(0.0, 0.0, 0.4) == (Gesture.WINK_LEFT,)
    detector.update(0.0, 0.9, 0.6)
    assert detector.update(0.0, 0.0, 0.8) == (Gesture.WINK_RIGHT,)


def test_timestamps_must_be_monotonic() -> None:
    detector = BlinkDetector()
    detector.update(0.0, 0.0, 1.0)
    try:
        detector.update(0.0, 0.0, 0.5)
    except ValueError as error:
        assert "monotonic" in str(error)
    else:
        raise AssertionError("expected non-monotonic timestamp to fail")
