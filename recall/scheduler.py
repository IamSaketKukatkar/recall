"""SM-2 spaced repetition (the SuperMemo 2 algorithm, as published by Piotr Wozniak).

Quality is graded 0-5. The UI maps its four buttons to: Again = 1, Hard = 3, Good = 4,
Easy = 5. An auto-graded wrong answer counts as 1 and a right one as 4.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

GRADES = {"again": 1, "hard": 3, "good": 4, "easy": 5}
MIN_EASE = 1.3
MASTERED_INTERVAL = 21  # days; a common convention for a "mature" card


@dataclass
class CardState:
    ease: float = 2.5
    interval: int = 0
    reps: int = 0
    lapses: int = 0
    due: date | None = None


def review(state: CardState, quality: int, today: date) -> CardState:
    """Return the new state after one review with ``quality`` (0-5)."""
    if not 0 <= quality <= 5:
        raise ValueError("quality must be between 0 and 5")
    if quality < 3:
        # A failed recall restarts the repetitions and leaves the ease factor unchanged.
        return CardState(state.ease, 1, 0, state.lapses + 1, today + timedelta(days=1))
    ease = state.ease + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    ease = max(MIN_EASE, round(ease, 4))
    reps = state.reps + 1
    if reps == 1:
        interval = 1
    elif reps == 2:
        interval = 6
    else:
        interval = max(1, round(state.interval * ease))
    return CardState(ease, interval, reps, state.lapses, today + timedelta(days=interval))


def next_intervals(state: CardState, today: date) -> dict[str, int]:
    """Preview the interval (days) each grade button would give, for button labels."""
    return {name: review(state, q, today).interval for name, q in GRADES.items()}
