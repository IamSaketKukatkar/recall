"""Anki-compatible CSV export.

Anki's text importer reads the ``#separator``, ``#html`` and ``#tags column`` header lines, so
the file imports as Front / Back / Tags with no manual mapping (File > Import in Anki 2.1.55+).
"""

from __future__ import annotations

import csv
import html
import io
import re
from collections.abc import Iterable

from .models import BLANK, TYPE_LABELS


def _tag(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", text.strip()).strip("_").lower() or "general"


def front_back(q: dict) -> tuple[str, str]:
    prompt = html.escape(q["prompt"]).replace(BLANK, "<b>_____</b>")
    if q["type"] == "mcq":
        letters = "ABCDEFG"
        opts = "<br>".join(
            f"{letters[i]}. {html.escape(o)}" for i, o in enumerate(q.get("options", []))
        )
        front = f"{prompt}<br><br>{opts}"
    elif q["type"] == "tf":
        front = f"True or false? {prompt}"
    else:
        front = prompt
    back = (
        f"<b>{html.escape(q['answer'])}</b><br><br><i>Source:</i> {html.escape(q['source_text'])}"
    )
    return front, back


def to_anki_csv(questions: Iterable[dict], deck_name: str = "") -> str:
    buf = io.StringIO()
    buf.write("#separator:Comma\n#html:true\n#tags column:3\n")
    if deck_name:
        buf.write(f"#deck:Recall::{deck_name.replace(',', ' ')}\n")
    w = csv.writer(buf, lineterminator="\n")
    for q in questions:
        front, back = front_back(q)
        tags = " ".join(
            ["recall", _tag(q.get("type", "")), _tag(q.get("topic", "general"))]
            + ([_tag(deck_name)] if deck_name else [])
        )
        w.writerow([front, back, tags])
    return buf.getvalue()


__all__ = ["TYPE_LABELS", "front_back", "to_anki_csv"]
