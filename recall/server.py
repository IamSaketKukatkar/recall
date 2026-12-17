"""FastAPI app: JSON API plus the static single-page study UI."""

from __future__ import annotations

import base64
import hashlib
import os
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .documents import DocumentError, clean_text, load_bytes, sample, samples
from .export import to_anki_csv
from .llm import llm_available
from .models import QUESTION_TYPES, TYPE_LABELS
from .pipeline import build_questions
from .scheduler import GRADES
from .store import Store
from .verifier import CHECK_LABELS

STATIC = Path(__file__).parent / "static"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_COUNT = 40


def home() -> Path:
    return Path(os.environ.get("RECALL_HOME", ".recall"))


def _inline_script_hashes(html: str) -> list[str]:
    hashes = []
    for body in re.findall(r"<script>(.*?)</script>", html, re.S):
        digest = hashlib.sha256(body.encode()).digest()
        hashes.append(f"'sha256-{base64.b64encode(digest).decode()}'")
    return hashes


class ReviewIn(BaseModel):
    question_id: int
    grade: str | None = Field(default=None, description="again | hard | good | easy")
    correct: bool | None = None


def _q_out(q) -> dict[str, Any]:
    d = q.to_dict()
    d.pop("distractors", None)
    return d


def create_app(
    store: Store | None = None,
    demo: bool = False,
    today: Callable[[], date] = date.today,
) -> FastAPI:
    app = FastAPI(
        title="Recall",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.store = store or Store(home() / "recall.db")
    app.state.demo = demo
    index_html = (STATIC / "index.html").read_text(encoding="utf-8")
    csp = "; ".join(
        [
            "default-src 'self'",
            f"script-src 'self' {' '.join(_inline_script_hashes(index_html))}",
            "style-src 'self'",
            # Progress bars and the ring set widths and offsets through style attributes.
            "style-src-attr 'unsafe-inline'",
            "font-src 'self'",
            "img-src 'self' data:",
            "connect-src 'self'",
            "base-uri 'none'",
            "frame-ancestors 'none'",
            "form-action 'self'",
        ]
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        if response.headers.get("content-type", "").startswith("text/html"):
            response.headers["Content-Security-Policy"] = csp
        return response

    def st() -> Store:
        return app.state.store

    # -- pages -----------------------------------------------------------------------
    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def index() -> HTMLResponse:
        return HTMLResponse(index_html)

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon() -> FileResponse:
        return FileResponse(STATIC / "favicon.svg", media_type="image/svg+xml")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    # -- meta ------------------------------------------------------------------------
    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/config")
    def config() -> dict[str, Any]:
        return {
            "version": __version__,
            "demo": app.state.demo,
            "llm_available": llm_available(),
            "types": [{"id": t, "label": TYPE_LABELS[t]} for t in QUESTION_TYPES],
            "checks": CHECK_LABELS,
            "today": today().isoformat(),
        }

    @app.get("/api/samples")
    def list_samples() -> list[dict[str, Any]]:
        return [{"slug": s.slug, "title": s.title, "words": s.words} for s in samples()]

    # -- generation ------------------------------------------------------------------
    @app.post("/api/generate")
    async def generate(
        text: str = Form(""),
        sample_slug: str = Form("", alias="sample"),
        name: str = Form(""),
        count: int = Form(12),
        types: str = Form(",".join(QUESTION_TYPES)),
        use_llm: bool = Form(False),
        save: bool = Form(True),
        file: UploadFile | None = File(None),
    ) -> dict[str, Any]:
        source_name = "pasted notes"
        try:
            if file is not None and file.filename:
                data = await file.read()
                if len(data) > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "File is larger than 20 MB.")
                body = load_bytes(file.filename, data)
                source_name = file.filename
                default_name = Path(file.filename).stem.replace("-", " ").replace("_", " ")
            elif sample_slug:
                s = sample(sample_slug)
                body, source_name, default_name = s.text, f"{s.slug}.md (bundled sample)", s.title
            else:
                body = clean_text(text)
                if len(body.strip()) < 80:
                    raise DocumentError("Paste at least a paragraph of notes (80+ characters).")
                first = body.strip().splitlines()[0].lstrip("# ").strip()
                default_name = first[:60] if len(first) <= 60 else "Pasted notes"
        except DocumentError as exc:
            raise HTTPException(400, str(exc)) from exc
        wanted = tuple(t for t in types.split(",") if t in QUESTION_TYPES)
        if not wanted:
            raise HTTPException(400, "Pick at least one question type.")
        if use_llm and not llm_available():
            raise HTTPException(
                400, "Optional LLM is not configured: set RECALL_LLM_BASE_URL and RECALL_LLM_MODEL."
            )
        count = max(1, min(MAX_COUNT, count))
        res = build_questions(body, count=count, types=wanted, use_llm=use_llm)
        deck_id = None
        if save and res.accepted:
            deck_id = st().add_deck(
                (name.strip() or default_name)[:80],
                body,
                res.accepted,
                res.rejected,
                verdicts=dict(enumerate(res.verdicts)),
                source_name=source_name,
                stats=res.stats(),
            )
        return {
            "deck_id": deck_id,
            "name": (name.strip() or default_name)[:80],
            "stats": res.stats(),
            "llm_error": res.llm_error,
            "accepted": [
                {**_q_out(q), "checks": v.to_dict()["checks"]}
                for q, v in zip(res.accepted, res.verdicts, strict=True)
            ],
            "rejected": [
                {**_q_out(q), "reasons": v.reasons, "checks": v.to_dict()["checks"]}
                for q, v in res.rejected
            ],
        }

    # -- decks -----------------------------------------------------------------------
    @app.get("/api/decks")
    def decks() -> list[dict[str, Any]]:
        return st().decks()

    def _deck(deck_id: int) -> dict[str, Any]:
        d = st().deck(deck_id)
        if d is None:
            raise HTTPException(404, "Deck not found")
        return d

    @app.get("/api/decks/{deck_id}")
    def deck(deck_id: int) -> dict[str, Any]:
        d = _deck(deck_id)
        d.pop("text")
        return d

    @app.get("/api/decks/{deck_id}/source")
    def deck_source(deck_id: int) -> dict[str, Any]:
        d = _deck(deck_id)
        return {"id": d["id"], "name": d["name"], "text": d["text"]}

    @app.delete("/api/decks/{deck_id}")
    def delete_deck(deck_id: int) -> dict[str, bool]:
        if not st().delete_deck(deck_id):
            raise HTTPException(404, "Deck not found")
        return {"deleted": True}

    def _csv(questions: list[dict], deck_name: str, filename: str) -> Response:
        safe = re.sub(r"[^A-Za-z0-9_-]+", "-", filename).strip("-") or "recall"
        return Response(
            to_anki_csv(questions, deck_name),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe}.csv"'},
        )

    @app.get("/api/decks/{deck_id}/export.csv")
    def export_deck(deck_id: int) -> Response:
        d = _deck(deck_id)
        return _csv(d["questions"], d["name"], f"recall-{d['name']}")

    @app.get("/api/export.csv")
    def export_all() -> Response:
        return _csv(st().questions(), "", "recall-all-decks")

    # -- study -----------------------------------------------------------------------
    @app.get("/api/study")
    def study(deck: int | None = None, limit: int = 20) -> dict[str, Any]:
        queue = st().queue(today(), deck_id=deck, limit=max(1, min(100, limit)))
        return {"today": today().isoformat(), "cards": queue}

    @app.post("/api/review")
    def post_review(body: ReviewIn) -> dict[str, Any]:
        if body.grade is not None:
            if body.grade not in GRADES:
                raise HTTPException(400, f"grade must be one of {', '.join(GRADES)}")
            quality = GRADES[body.grade]
            correct = quality >= 3 if body.correct is None else body.correct
        elif body.correct is not None:
            correct = body.correct
            quality = GRADES["good"] if correct else GRADES["again"]
        else:
            raise HTTPException(400, "Send a grade or whether the answer was correct.")
        try:
            card = st().record_review(body.question_id, quality, correct, today())
        except KeyError as exc:
            raise HTTPException(404, "Question not found") from exc
        return {"card": card, "progress": st().progress(today())}

    @app.get("/api/progress")
    def progress() -> dict[str, Any]:
        return st().progress(today())

    return app


def demo_app() -> FastAPI:
    """App factory for ``serve --demo``: a fresh demo database seeded with the samples."""
    from .demo import seed_demo

    path = home() / "demo.db"
    for suffix in ("", "-wal", "-shm", "-journal"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)
    store = Store(path)
    seed_demo(store, date.today())
    return create_app(store, demo=True)


def default_app() -> FastAPI:
    return create_app()
