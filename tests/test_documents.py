import io

import docx
import pytest

from recall.documents import DocumentError, clean_text, load_bytes, load_path, sample, samples

BODY = "Photosynthesis happens in chloroplasts. Chlorophyll absorbs red and blue light. " * 3


def _pdf_bytes(text: str) -> bytes:
    """A minimal one-page PDF with a single line of Helvetica text."""
    stream = f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n".encode() + o + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    )
    return out.getvalue()


def test_text_and_markdown():
    assert "chloroplasts" in load_bytes("n.md", BODY.encode())
    assert "chloroplasts" in load_bytes("n.txt", BODY.encode("latin-1"))


def test_docx_headings_become_markdown():
    d = docx.Document()
    d.add_heading("Light reactions", level=1)
    d.add_paragraph(BODY)
    buf = io.BytesIO()
    d.save(buf)
    text = load_bytes("chapter.docx", buf.getvalue())
    assert "## Light reactions" in text and "Chlorophyll absorbs" in text


def test_pdf():
    text = load_bytes("c.pdf", _pdf_bytes(BODY[:160]))
    assert "Chlorophyll absorbs" in text


def test_errors(tmp_path):
    with pytest.raises(DocumentError, match="Unsupported"):
        load_bytes("x.exe", b"abc")
    with pytest.raises(DocumentError, match="Not enough text"):
        load_bytes("x.txt", b"short")
    with pytest.raises(DocumentError):
        load_bytes("x.pdf", b"not a pdf at all")
    with pytest.raises(DocumentError, match="not found"):
        load_path(tmp_path / "missing.md")
    with pytest.raises(DocumentError):
        sample("nope")


def test_load_path(tmp_path):
    p = tmp_path / "n.md"
    p.write_text(BODY)
    assert load_path(p).startswith("Photosynthesis")


def test_clean_text():
    assert clean_text("photo-\nsynthesis\r\n\n\n\nx  y") == "photosynthesis\n\nx y\n"


def test_samples():
    s = samples()
    assert [x.slug for x in s] == ["indian-constitution", "neural-networks", "photosynthesis"]
    assert all(x.words > 400 for x in s)
