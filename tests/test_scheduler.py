from datetime import date

import pytest

from recall.scheduler import CardState, next_intervals, review

D = date(2026, 1, 1)


def test_first_reviews_follow_sm2():
    s = review(CardState(), 4, D)
    assert (s.reps, s.interval) == (1, 1)
    s = review(s, 4, D)
    assert (s.reps, s.interval) == (2, 6)
    s = review(s, 4, D)
    assert s.reps == 3 and s.interval == round(6 * s.ease)


def test_ease_changes_with_quality():
    assert review(CardState(), 5, D).ease == pytest.approx(2.6)
    assert review(CardState(), 4, D).ease == pytest.approx(2.5)
    assert review(CardState(), 3, D).ease == pytest.approx(2.36)


def test_failure_resets_and_keeps_ease():
    s = CardState(ease=2.2, interval=15, reps=4)
    f = review(s, 1, D)
    assert (f.reps, f.interval, f.lapses, f.ease) == (0, 1, 1, 2.2)
    assert f.due == date(2026, 1, 2)


def test_ease_floor():
    s = CardState(ease=1.31)
    assert review(s, 3, D).ease == 1.3


def test_bad_quality():
    with pytest.raises(ValueError):
        review(CardState(), 6, D)


def test_next_intervals():
    iv = next_intervals(CardState(ease=2.5, interval=6, reps=2), D)
    assert iv["again"] == 1 and iv["easy"] >= iv["good"] >= iv["hard"]
