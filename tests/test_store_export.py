import csv
import io
from datetime import timedelta

from recall.demo import seed_demo
from recall.export import front_back, to_anki_csv
from recall.pipeline import build_questions


def _deck(store, doc, count=8):
    res = build_questions(doc, count=count)
    return store.add_deck(
        "Photo",
        doc,
        res.accepted,
        res.rejected,
        verdicts=dict(enumerate(res.verdicts)),
        stats=res.stats(),
    ), res


def test_add_and_read_deck(store, photo):
    deck_id, res = _deck(store, photo)
    d = store.deck(deck_id)
    assert d["name"] == "Photo" and len(d["questions"]) == len(res.accepted)
    assert len(d["rejected"]) == len(res.rejected)
    assert d["questions"][0]["checks"][0]["name"] == "well_formed"
    assert store.decks()[0]["questions"] == len(res.accepted)
    assert store.deck(999) is None


def test_queue_and_review(store, photo, today):
    _, res = _deck(store, photo)
    q = store.queue(today)
    assert len(q) == len(res.accepted) and all(c["due"] is None for c in q)
    card = store.record_review(q[0]["id"], 4, True, today)
    assert card["interval"] == 1
    q2 = store.queue(today)
    assert q[0]["id"] not in [c["id"] for c in q2]
    assert q[0]["id"] in [c["id"] for c in store.queue(today + timedelta(days=1))]
    assert set(q[0]["intervals"]) == {"again", "hard", "good", "easy"}


def test_review_unknown(store, today):
    import pytest

    with pytest.raises(KeyError):
        store.record_review(42, 4, True, today)


def test_progress_streak_and_weak_topics(store, photo, today):
    _deck(store, photo, count=12)
    cards = store.queue(today)
    for back in (3, 2, 1, 0):
        day = today - timedelta(days=back)
        store.record_review(cards[0]["id"], 1, False, day)
        store.record_review(cards[1]["id"], 4, True, day)
    p = store.progress(today)
    assert p["streak"] == 4
    assert p["reviewed_today"] == 2
    assert p["reviews"] == 8 and p["accuracy"] == 0.5
    assert len(p["activity"]) == 14 and p["activity"][-1]["reviews"] == 2
    weak = p["weak_topics"]
    assert weak and weak[0]["accuracy"] < 0.8


def test_streak_counts_from_yesterday(store, photo, today):
    _deck(store, photo, count=4)
    c = store.queue(today)[0]
    store.record_review(c["id"], 4, True, today - timedelta(days=1))
    assert store.progress(today)["streak"] == 1
    assert store.progress(today + timedelta(days=2))["streak"] == 0


def test_delete_cascades(store, photo, today):
    deck_id, _ = _deck(store, photo)
    store.record_review(store.queue(today)[0]["id"], 4, True, today)
    assert store.delete_deck(deck_id)
    assert store.questions() == [] and store.progress(today)["reviews"] == 0
    assert not store.delete_deck(deck_id)


def test_anki_csv(store, photo):
    deck_id, _ = _deck(store, photo)
    d = store.deck(deck_id)
    text = to_anki_csv(d["questions"], "Photo, basics")
    lines = text.splitlines()
    assert lines[:3] == ["#separator:Comma", "#html:true", "#tags column:3"]
    assert lines[3].startswith("#deck:Recall::Photo  basics")
    rows = list(csv.reader(io.StringIO("\n".join(lines[4:]))))
    assert len(rows) == len(d["questions"]) and all(len(r) == 3 for r in rows)
    assert all("recall" in r[2].split() for r in rows)


def test_front_back_formats():
    q = {
        "type": "mcq",
        "prompt": "A _____ <b>",
        "answer": "x",
        "options": ["x", "y"],
        "source_text": "S",
    }
    front, back = front_back(q)
    assert "A. x" in front and "&lt;b&gt;" in front and "<b>x</b>" in back
    tf = front_back({**q, "type": "tf", "prompt": "Sky is blue."})[0]
    assert tf.startswith("True or false?")


def test_demo_seed(store, today):
    info = seed_demo(store, today)
    assert len(info["decks"]) == 3 and info["simulated_reviews"] > 0
    p = store.progress(today)
    assert p["cards"] == 48 and p["reviewed_today"] == 0 and p["streak"] >= 1
