"""Measure the verifier against a hand-labelled set of good and bad questions.

The positive class is "good question". The verifier "predicts good" when it accepts a question.

- precision: of the questions the verifier accepts, the share that are labelled good
- recall: of the questions labelled good, the share the verifier accepts
- bad caught: of the questions labelled bad, the share the verifier rejects (per defect too)

Items are verified in file order with one verifier per document, so duplicate detection works
exactly as it does during generation.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from .documents import sample
from .generator import Generator
from .models import QUESTION_TYPES, Question
from .pipeline import build_questions
from .text import find_span
from .verifier import CHECK_NAMES, Verifier


@dataclass
class Item:
    id: str
    doc: str
    question: Question
    label: str
    defect: str
    note: str


def load_labelled(path: str | Path | None = None) -> list[Item]:
    if path is None:
        raw = (resources.files("recall") / "data" / "labelled.jsonl").read_text(encoding="utf-8")
    else:
        raw = Path(path).read_text(encoding="utf-8")
    items = []
    texts: dict[str, str] = {}
    for line in raw.splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        if d["doc"] not in texts:
            texts[d["doc"]] = sample(d["doc"]).text
        text = texts[d["doc"]]
        span = find_span(text, d["source"])
        q = Question(
            type=d["type"],
            prompt=d["prompt"],
            answer=d["answer"],
            source_start=span[0] if span else -1,
            source_end=span[1] if span else -1,
            source_text=d["source"],
            options=d.get("options", []),
        )
        items.append(Item(d["id"], d["doc"], q, d["label"], d.get("defect", ""), d.get("note", "")))
    return items


def evaluate(items: list[Item] | None = None, disabled: frozenset[str] = frozenset()) -> dict:
    items = items if items is not None else load_labelled()
    verifiers: dict[str, Verifier] = {}
    rows = []
    for it in items:
        q = Question.from_dict(it.question.to_dict())  # the verifier may re-anchor citations
        v = verifiers.setdefault(it.doc, Verifier(sample(it.doc).text, disabled=disabled))
        verdict = v.verify(q)
        rows.append(
            {
                "id": it.id,
                "doc": it.doc,
                "type": it.question.type,
                "label": it.label,
                "defect": it.defect,
                "accepted": verdict.accepted,
                "failed": verdict.failed,
                "reasons": verdict.reasons,
                "correct": verdict.accepted == (it.label == "good"),
            }
        )
    tp = sum(r["accepted"] and r["label"] == "good" for r in rows)
    fp = sum(r["accepted"] and r["label"] == "bad" for r in rows)
    fn = sum(not r["accepted"] and r["label"] == "good" for r in rows)
    tn = sum(not r["accepted"] and r["label"] == "bad" for r in rows)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    defects: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "caught": 0})
    for r in rows:
        if r["label"] == "bad":
            defects[r["defect"]]["total"] += 1
            defects[r["defect"]]["caught"] += int(not r["accepted"])
    by_type: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "correct": 0})
    for r in rows:
        by_type[r["type"]]["total"] += 1
        by_type[r["type"]]["correct"] += int(r["correct"])
    return {
        "items": len(rows),
        "good": tp + fn,
        "bad": fp + tn,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "accuracy": (tp + tn) / len(rows) if rows else 0.0,
        "bad_caught": tn / (fp + tn) if fp + tn else 0.0,
        "defects": dict(sorted(defects.items())),
        "by_type": dict(by_type),
        "rows": rows,
    }


def ablation(items: list[Item] | None = None) -> list[dict]:
    """Precision and recall with each check switched off in turn."""
    items = items if items is not None else load_labelled()
    out = []
    for name in ("none", *CHECK_NAMES):
        r = evaluate(items, frozenset() if name == "none" else frozenset({name}))
        out.append(
            {k: r[k] for k in ("precision", "recall", "f1", "bad_caught", "tp", "fp")}
            | {"disabled": name}
        )
    return out


def generation_stats(count: int = 16, seed: int = 0) -> list[dict]:
    """Run the offline generator plus verifier on each bundled sample chapter."""
    from .documents import samples

    out = []
    for s in samples():
        res = build_questions(s.text, count=count, types=QUESTION_TYPES, seed=seed)
        st = res.stats()
        out.append(
            {
                "sample": s.slug,
                "words": s.words,
                "sentences": len(Generator(s.text).sentences),
                "evaluated": st["accepted"] + st["rejected"],
                **st,
            }
        )
    return out


def format_report(
    result: dict, gen: list[dict] | None = None, abl: list[dict] | None = None
) -> str:
    lines = [
        "Verifier evaluation on the hand-labelled set",
        f"  items: {result['items']} ({result['good']} good, {result['bad']} bad)",
        "",
        "                 labelled good   labelled bad",
        f"  accepted       {result['tp']:>13}   {result['fp']:>12}",
        f"  rejected       {result['fn']:>13}   {result['tn']:>12}",
        "",
        f"  precision   {result['precision']:.3f}   (accepted questions that are good)",
        f"  recall      {result['recall']:.3f}   (good questions that are accepted)",
        f"  F1          {result['f1']:.3f}",
        f"  bad caught  {result['bad_caught']:.3f}   (bad questions that are rejected)",
        "",
        "  bad questions caught, by defect:",
    ]
    for name, d in result["defects"].items():
        lines.append(f"    {name:<22} {d['caught']}/{d['total']}")
    misses = [r for r in result["rows"] if not r["correct"]]
    if misses:
        lines += ["", "  disagreements with the labels:"]
        for r in misses:
            what = "accepted a bad question" if r["accepted"] else "rejected a good question"
            why = f" ({r['defect']})" if r["defect"] else f": {r['reasons'][0]}"
            lines.append(f"    {r['id']}  {what}{why}")
    if abl:
        lines += [
            "",
            "  ablation (one check switched off at a time):",
            "    disabled                  precision  recall  bad caught",
        ]
        for a in abl:
            lines.append(
                f"    {a['disabled']:<24}  {a['precision']:>9.3f}  {a['recall']:>6.3f}  "
                f"{a['bad_caught']:>10.3f}"
            )
    if gen:
        lines += ["", "Offline generation on the bundled samples (16 requested, all four types)"]
        lines.append("  sample                  candidates  accepted  rejected  top rejection")
        for g in gen:
            top = max(g["rejection_reasons"].items(), key=lambda kv: kv[1], default=("-", 0))
            lines.append(
                f"  {g['sample']:<22}  {g['evaluated']:>10}  {g['accepted']:>8}  "
                f"{g['rejected']:>8}  {top[0]} ({top[1]})"
            )
    return "\n".join(lines)
