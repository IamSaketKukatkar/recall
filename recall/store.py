"""SQLite storage for decks, verified questions, rejected candidates, cards and reviews."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .models import Question, Verdict
from .scheduler import MASTERED_INTERVAL, CardState, next_intervals, review

SCHEMA = """
CREATE TABLE IF NOT EXISTS decks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    source_name TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    stats TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    deck_id INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
    type TEXT NOT NULL,
    prompt TEXT NOT NULL,
    answer TEXT NOT NULL,
    options TEXT NOT NULL DEFAULT '[]',
    source_start INTEGER NOT NULL,
    source_end INTEGER NOT NULL,
    source_text TEXT NOT NULL,
    topic TEXT NOT NULL,
    origin TEXT NOT NULL,
    checks TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS rejected (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    deck_id INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
    type TEXT NOT NULL,
    prompt TEXT NOT NULL,
    answer TEXT NOT NULL,
    options TEXT NOT NULL DEFAULT '[]',
    source_text TEXT NOT NULL,
    origin TEXT NOT NULL,
    reasons TEXT NOT NULL,
    checks TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cards (
    question_id INTEGER PRIMARY KEY REFERENCES questions(id) ON DELETE CASCADE,
    ease REAL NOT NULL DEFAULT 2.5,
    interval INTEGER NOT NULL DEFAULT 0,
    reps INTEGER NOT NULL DEFAULT 0,
    lapses INTEGER NOT NULL DEFAULT 0,
    due TEXT,
    last_reviewed TEXT
);
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    ts TEXT NOT NULL,
    quality INTEGER NOT NULL,
    correct INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_questions_deck ON questions(deck_id);
CREATE INDEX IF NOT EXISTS idx_reviews_day ON reviews(day);
"""


_CARD_SELECT = (
    "SELECT q.*, c.ease, c.interval, c.reps, c.lapses, c.due, c.last_reviewed,"
    " d.name AS deck FROM questions q JOIN cards c ON c.question_id = q.id"
    " JOIN decks d ON d.id = q.deck_id"
)


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    # ------------------------------------------------------------------ decks

    def add_deck(
        self,
        name: str,
        text: str,
        accepted: list[Question],
        rejected: list[tuple[Question, Verdict]],
        verdicts: dict[int, Verdict] | None = None,
        source_name: str = "",
        stats: dict | None = None,
        created_at: datetime | None = None,
    ) -> int:
        created = (created_at or datetime.now()).isoformat(timespec="seconds")
        with self._lock, self.db:
            cur = self.db.execute(
                "INSERT INTO decks (name, source_name, text, created_at, stats) VALUES (?,?,?,?,?)",
                (name, source_name, text, created, json.dumps(stats or {})),
            )
            deck_id = int(cur.lastrowid)
            for i, q in enumerate(accepted):
                checks = verdicts[i].to_dict()["checks"] if verdicts and i in verdicts else []
                cur = self.db.execute(
                    "INSERT INTO questions (deck_id, type, prompt, answer, options, source_start,"
                    " source_end, source_text, topic, origin, checks)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        deck_id,
                        q.type,
                        q.prompt,
                        q.answer,
                        json.dumps(q.options),
                        q.source_start,
                        q.source_end,
                        q.source_text,
                        q.topic,
                        q.origin,
                        json.dumps(checks),
                    ),
                )
                q.id = int(cur.lastrowid)
                self.db.execute("INSERT INTO cards (question_id) VALUES (?)", (q.id,))
            for q, v in rejected:
                self.db.execute(
                    "INSERT INTO rejected (deck_id, type, prompt, answer, options, source_text,"
                    " origin, reasons, checks) VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        deck_id,
                        q.type,
                        q.prompt,
                        q.answer,
                        json.dumps(q.options),
                        q.source_text,
                        q.origin,
                        json.dumps(v.reasons),
                        json.dumps(v.to_dict()["checks"]),
                    ),
                )
        return deck_id

    def decks(self) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT d.id, d.name, d.source_name, d.created_at, d.stats, length(d.text) AS chars,"
            " (SELECT COUNT(*) FROM questions q WHERE q.deck_id = d.id) AS questions,"
            " (SELECT COUNT(*) FROM rejected r WHERE r.deck_id = d.id) AS rejected"
            " FROM decks d ORDER BY d.id"
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["stats"] = json.loads(d["stats"])
            out.append(d)
        return out

    def deck(self, deck_id: int) -> dict[str, Any] | None:
        row = self.db.execute("SELECT * FROM decks WHERE id = ?", (deck_id,)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["stats"] = json.loads(d["stats"])
        d["questions"] = self.questions(deck_id)
        d["rejected"] = [
            {
                **dict(r),
                "options": json.loads(r["options"]),
                "reasons": json.loads(r["reasons"]),
                "checks": json.loads(r["checks"]),
            }
            for r in self.db.execute(
                "SELECT * FROM rejected WHERE deck_id = ? ORDER BY id", (deck_id,)
            )
        ]
        return d

    def delete_deck(self, deck_id: int) -> bool:
        with self._lock, self.db:
            cur = self.db.execute("DELETE FROM decks WHERE id = ?", (deck_id,))
        return cur.rowcount > 0

    def questions(self, deck_id: int | None = None) -> list[dict[str, Any]]:
        sql = _CARD_SELECT
        args: tuple = ()
        if deck_id is not None:
            sql += " WHERE q.deck_id = ?"
            args = (deck_id,)
        sql += " ORDER BY q.deck_id, q.source_start, q.id"
        return [self._q(r) for r in self.db.execute(sql, args)]

    @staticmethod
    def _q(r: sqlite3.Row) -> dict[str, Any]:
        d = dict(r)
        d["options"] = json.loads(d["options"])
        d["checks"] = json.loads(d["checks"])
        return d

    # ------------------------------------------------------------------ study

    def queue(self, today: date, deck_id: int | None = None, limit: int = 20) -> list[dict]:
        """Due cards first (most overdue first), then new cards in source order."""
        today_s = today.isoformat()
        sql = _CARD_SELECT + " WHERE (c.due IS NULL OR c.due <= ?)"
        args: list = [today_s]
        if deck_id is not None:
            sql += " AND q.deck_id = ?"
            args.append(deck_id)
        sql += " ORDER BY (c.due IS NULL), c.due, q.deck_id, q.source_start LIMIT ?"
        args.append(limit)
        out = []
        for r in self.db.execute(sql, args):
            d = self._q(r)
            d["intervals"] = next_intervals(self._state(d), today)
            out.append(d)
        return out

    @staticmethod
    def _state(d: dict) -> CardState:
        due = date.fromisoformat(d["due"]) if d.get("due") else None
        return CardState(d["ease"], d["interval"], d["reps"], d["lapses"], due)

    def record_review(
        self, question_id: int, quality: int, correct: bool, today: date, ts: datetime | None = None
    ) -> dict[str, Any]:
        row = self.db.execute(
            "SELECT * FROM cards WHERE question_id = ?", (question_id,)
        ).fetchone()
        if row is None:
            raise KeyError(question_id)
        new = review(self._state(dict(row)), quality, today)
        stamp = (ts or datetime.now()).isoformat(timespec="seconds")
        with self._lock, self.db:
            self.db.execute(
                "UPDATE cards SET ease=?, interval=?, reps=?, lapses=?, due=?, last_reviewed=?"
                " WHERE question_id=?",
                (
                    new.ease,
                    new.interval,
                    new.reps,
                    new.lapses,
                    new.due.isoformat(),
                    today.isoformat(),
                    question_id,
                ),
            )
            self.db.execute(
                "INSERT INTO reviews (question_id, day, ts, quality, correct) VALUES (?,?,?,?,?)",
                (question_id, today.isoformat(), stamp, quality, int(correct)),
            )
        return {
            "ease": new.ease,
            "interval": new.interval,
            "reps": new.reps,
            "lapses": new.lapses,
            "due": new.due.isoformat(),
        }

    # ------------------------------------------------------------------ progress

    def progress(self, today: date, days: int = 14) -> dict[str, Any]:
        cards = self.db.execute(
            "SELECT c.*, q.topic, q.deck_id, d.name AS deck FROM cards c"
            " JOIN questions q ON q.id = c.question_id JOIN decks d ON d.id = q.deck_id"
        ).fetchall()
        reviews = self.db.execute(
            "SELECT r.*, q.topic, d.name AS deck FROM reviews r"
            " JOIN questions q ON q.id = r.question_id JOIN decks d ON d.id = q.deck_id"
        ).fetchall()
        today_s = today.isoformat()
        total = len(cards)
        new = sum(1 for c in cards if c["due"] is None)
        due_today = sum(1 for c in cards if c["due"] is not None and c["due"] <= today_s)
        mastered = sum(1 for c in cards if c["interval"] >= MASTERED_INTERVAL)
        learning = total - new - mastered
        reviewed_today = sum(1 for r in reviews if r["day"] == today_s)

        per_day: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for r in reviews:
            per_day[r["day"]][0] += 1
            per_day[r["day"]][1] += r["correct"]
        activity = []
        for i in range(days - 1, -1, -1):
            d = (today - timedelta(days=i)).isoformat()
            n, c = per_day.get(d, [0, 0])
            activity.append({"day": d, "reviews": n, "correct": c})

        streak = 0
        d = today if per_day.get(today_s) else today - timedelta(days=1)
        while per_day.get(d.isoformat()):
            streak += 1
            d -= timedelta(days=1)

        topics: dict[tuple[str, str], dict[str, int]] = defaultdict(
            lambda: {"reviews": 0, "correct": 0, "cards": 0, "lapses": 0}
        )
        for c in cards:
            t = topics[(c["deck"], c["topic"])]
            t["cards"] += 1
            t["lapses"] += c["lapses"]
        for r in reviews:
            t = topics[(r["deck"], r["topic"])]
            t["reviews"] += 1
            t["correct"] += r["correct"]
        topic_rows = []
        for (deck, topic), t in topics.items():
            acc = t["correct"] / t["reviews"] if t["reviews"] else None
            topic_rows.append({"deck": deck, "topic": topic, **t, "accuracy": acc})
        weak = sorted(
            (t for t in topic_rows if t["reviews"] >= 2 and t["accuracy"] is not None),
            key=lambda t: (t["accuracy"], -t["lapses"], -t["reviews"]),
        )
        n_rev = len(reviews)
        return {
            "today": today_s,
            "cards": total,
            "new": new,
            "learning": learning,
            "mastered": mastered,
            "due_today": due_today,
            "reviewed_today": reviewed_today,
            "streak": streak,
            "reviews": n_rev,
            "accuracy": (sum(r["correct"] for r in reviews) / n_rev) if n_rev else None,
            "activity": activity,
            "topics": sorted(topic_rows, key=lambda t: (t["deck"], t["topic"])),
            "weak_topics": [t for t in weak if t["accuracy"] < 0.8][:5],
        }
