"""Demo data: the three bundled chapters as decks, plus a clearly labelled simulated history.

The study history in demo mode is produced by a deterministic simulated learner who reviews
the real SM-2 queue for the past nine days. It exists so the progress view has something to
show; the UI marks it as simulated. It is never mixed into a real database.
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime, time, timedelta

from .documents import samples
from .pipeline import build_questions
from .store import Store

DEMO_COUNT = 16
HISTORY_DAYS = 9


def _unit(*parts: object) -> float:
    digest = hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF


def seed_decks(store: Store, count: int = DEMO_COUNT) -> list[int]:
    ids = []
    for s in samples():
        res = build_questions(s.text, count=count)
        ids.append(
            store.add_deck(
                s.title,
                s.text,
                res.accepted,
                res.rejected,
                verdicts=dict(enumerate(res.verdicts)),
                source_name=f"{s.slug}.md (bundled sample)",
                stats=res.stats(),
            )
        )
    return ids


def simulate_history(store: Store, today: date, days: int = HISTORY_DAYS) -> int:
    """Review the due queue on each of the past ``days`` days with a simulated learner."""
    n = 0
    for back in range(days, 0, -1):
        day = today - timedelta(days=back)
        if back == 6:
            continue  # one rest day, so the streak is not simply the history length
        cards = [c for d in store.decks() for c in store.queue(day, deck_id=d["id"], limit=4)]
        for i, card in enumerate(cards):
            # Topic difficulty is fixed per topic; repeated success makes recall likelier.
            difficulty = 0.45 + 0.5 * _unit("topic", card["topic"])
            p = min(0.97, difficulty + 0.12 * card["reps"])
            correct = _unit("answer", card["id"], back) < p
            quality = (5 if _unit("easy", card["id"], back) < 0.3 else 4) if correct else 1
            ts = datetime.combine(day, time(18, 0)) + timedelta(seconds=40 * i)
            store.record_review(card["id"], quality, correct, day, ts)
            n += 1
    return n


def seed_demo(store: Store, today: date) -> dict:
    deck_ids = seed_decks(store)
    reviews = simulate_history(store, today)
    return {"decks": deck_ids, "simulated_reviews": reviews}
