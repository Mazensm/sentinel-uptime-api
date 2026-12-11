import pytest

from app.services.stats import mean, percentile, uptime_percent


def test_uptime_percent():
    assert uptime_percent([]) is None
    assert uptime_percent([True, True, True, False]) == 75.0
    assert uptime_percent([True] * 3) == 100.0


def test_percentile_nearest_rank():
    values = [float(v) for v in range(1, 101)]
    assert percentile(values, 95) == 95.0
    assert percentile(values, 50) == 50.0
    assert percentile([42.0], 99) == 42.0
    assert percentile([], 95) is None


def test_percentile_rejects_bad_input():
    with pytest.raises(ValueError):
        percentile([1.0], 0)


def test_mean():
    assert mean([]) is None
    assert mean([100.0, 200.0]) == 150.0
