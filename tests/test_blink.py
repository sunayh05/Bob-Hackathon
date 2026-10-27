from eyecontrol.actions.blink import BlinkDetector, BlinkThresholds, Gesture


def test_default_thresholds_detect_presenter_closure_with_hysteresis() -> None:
    detector = BlinkDetector()
    assert detector.thresholds.close_score == 0.50
    assert detector.thresholds.open_score == 0.30
    assert detector.update(0.15, 0.22, 0.0) == ()
    assert detector.update(0.56, 0.60, 0.1) == ()
    assert detector.update(0.48, 0.46, 1.0) == ()
    assert detector.closure_seconds == 0.9
    assert detector.update(0.20, 0.25, 2.1) == (Gesture.VERY_LONG_BLINK,)


def test_default_thresholds_still_classify_short_closure_as_natural_blink() -> None:
    detector = BlinkDetector()
    detector.update(0.55, 0.60, 0.0)
    assert detector.update(0.20, 0.25, 0.2) == (Gesture.BLINK,)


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


def test_staggered_overlapping_closures_are_one_blink() -> None:
    detector = BlinkDetector()
    detector.update(0.0, 0.0, 0.0)
    detector.update(0.9, 0.0, 0.1)
    detector.update(0.9, 0.9, 0.25)
    assert detector.update(0.0, 0.9, 0.6) == ()
    assert detector.update(0.0, 0.0, 0.65) == (Gesture.LONG_BLINK,)


def test_very_long_blink_is_not_a_click() -> None:
    detector = BlinkDetector()
    detector.update(0.9, 0.9, 0.0)
    assert detector.update(0.9, 0.9, 1.5) == ()
    assert detector.update(0.0, 0.0, 1.6) == (Gesture.VERY_LONG_BLINK,)


def test_pause_fires_during_hold_once_without_release_click() -> None:
    detector = BlinkDetector()
    detector.update(0.9, 0.9, 0.0)
    assert detector.update(0.9, 0.9, 3.1) == (Gesture.PAUSE_TRACKING,)
    assert detector.update(0.9, 0.9, 3.5) == ()
    assert detector.update(0.0, 0.0, 3.6) == ()


def test_reset_discards_incomplete_blink() -> None:
    detector = BlinkDetector()
    detector.update(0.9, 0.9, 0.0)
    detector.reset()
    assert detector.update(0.0, 0.0, 1.0) == ()


def test_pause_threshold_crossed_on_release() -> None:
    detector = BlinkDetector()
    detector.update(0.9, 0.9, 0.0)
    assert detector.update(0.9, 0.9, 2.99) == ()
    assert detector.update(0.0, 0.0, 3.02) == (Gesture.PAUSE_TRACKING,)


def test_long_wink_before_bilateral_closure_does_not_count_toward_pause() -> None:
    detector = BlinkDetector()
    detector.update(0.9, 0.0, 0)
    detector.update(0.9, 0.9, 2.8)
    assert Gesture.PAUSE_TRACKING not in detector.update(0.9, 0.9, 3.1)
    assert Gesture.PAUSE_TRACKING not in detector.update(0.0, 0.0, 3.2)


def test_partial_reopening_and_hysteresis_band_do_not_accumulate_pause_time() -> None:
    detector = BlinkDetector()
    detector.update(0.9, 0.9, 0)
    detector.update(0.9, 0.9, 2)
    assert not detector.update(0.1, 0.9, 2.1)
    assert not detector.update(0.9, 0.9, 2.2)
    assert not detector.update(0.9, 0.9, 3.1)
    assert not detector.update(0.4, 0.4, 3.2)
    assert not detector.update(0.4, 0.4, 5)
    assert not detector.update(0.1, 0.1, 5.1)


def test_reliable_pause_is_still_available_after_partial_closure() -> None:
    detector = BlinkDetector()
    detector.update(0.9, 0.9, 0)
    detector.update(0.1, 0.9, 2)
    detector.update(0.9, 0.9, 2.1)
    assert detector.update(0.9, 0.9, 5.2) == (Gesture.PAUSE_TRACKING,)
    assert detector.update(0.1, 0.1, 5.3) == ()
