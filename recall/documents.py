"""Load study material from PDF, DOCX, Markdown or plain text, plus the bundled samples."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

SUPPORTED = (".pdf", ".docx", ".md", ".markdown", ".txt")
MAX_CHARS = 400_000


class DocumentError(ValueError):
    """Raised when a file cannot be read as study material."""


@dataclass(frozen=True)
class Sample:
    slug: str
    title: str
    text: str
    words: int


def clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("­", "")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # re-join words hyphenated across lines
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


def _pdf(data: bytes) -> str:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [p.extract_text() or "" for p in reader.pages]
    except Exception as exc:  # pypdf raises many error types for damaged files
        raise DocumentError(f"Could not read the PDF: {exc}") from exc
    # PDF lines are layout lines, not paragraphs: join lines inside a paragraph.
    joined = []
    for page in pages:
        page = re.sub(r"(?<![.!?:])\n(?!\n)", " ", page)
        joined.append(page)
    return "\n\n".join(joined)


def _docx(data: bytes) -> str:
    import docx

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise DocumentError(f"Could not read the DOCX file: {exc}") from exc
    lines = []
    for p in document.paragraphs:
        text = p.text.strip()
        if not text:
            continue
        style = (p.style.name or "").lower() if p.style is not None else ""
        if style.startswith("heading"):
            level = re.findall(r"\d", style)
            lines.append("#" * (int(level[0]) + 1 if level else 2) + " " + text)
        elif style == "title":
            lines.append("# " + text)
        else:
            lines.append(text)
    return "\n\n".join(lines)


def load_bytes(name: str, data: bytes) -> str:
    """Extract text from uploaded file bytes, choosing the reader by file extension."""
    suffix = Path(name).suffix.lower()
    if suffix not in SUPPORTED:
        raise DocumentError(
            f"Unsupported file type '{suffix or name}'. Use PDF, DOCX, Markdown or text."
        )
    if suffix == ".pdf":
        text = _pdf(data)
    elif suffix == ".docx":
        text = _docx(data)
    else:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("latin-1")
    text = clean_text(text)
    if len(text.strip()) < 80:
        raise DocumentError(
            "Not enough text to make questions from. A scanned PDF needs OCR first."
        )
    if len(text) > MAX_CHARS:
        raise DocumentError(f"The document is too long (limit {MAX_CHARS:,} characters).")
    return text


def load_path(path: str | Path) -> str:
    p = Path(path)
    if not p.is_file():
        raise DocumentError(f"File not found: {p}")
    return load_bytes(p.name, p.read_bytes())


def samples() -> list[Sample]:
    root = resources.files("recall") / "data" / "samples"
    out = []
    for entry in sorted(root.iterdir(), key=lambda e: e.name):
        if not entry.name.endswith(".md"):
            continue
        text = entry.read_text(encoding="utf-8")
        first = text.lstrip().splitlines()[0]
        title = first.lstrip("# ").strip() if first.startswith("#") else entry.name
        out.append(Sample(entry.name[:-3], title, text, len(text.split())))
    return out


def sample(slug: str) -> Sample:
    for s in samples():
        if s.slug == slug:
            return s
    raise DocumentError(f"Unknown sample '{slug}'")
