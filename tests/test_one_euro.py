import pytest

from eyecontrol.gaze.one_euro import OneEuroFilter


def test_filter_starts_at_first_value_and_smooths_step() -> None:
    filter_ = OneEuroFilter(min_cutoff=1.0, beta=0.0)
    assert filter_.filter(10.0, 0.0) == 10.0
    smoothed = filter_.filter(20.0, 0.1)
    assert 10.0 < smoothed < 20.0


def test_filter_rejects_non_increasing_timestamps() -> None:
    filter_ = OneEuroFilter()
    filter_.filter(1.0, 1.0)
    with pytest.raises(ValueError, match="timestamps"):
        filter_.filter(2.0, 1.0)
