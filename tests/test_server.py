import io

import pytest
from fastapi.testclient import TestClient

from recall.server import create_app
from tests.conftest import TODAY


@pytest.fixture
def client(store):
    return TestClient(create_app(store, today=lambda: TODAY))


def _make_deck(client, slug="photosynthesis", count=8):
    r = client.post("/api/generate", data={"sample": slug, "count": str(count)})
    assert r.status_code == 200, r.text
    return r.json()


def test_index_has_csp_with_script_hash(client):
    r = client.get("/")
    assert r.status_code == 200
    csp = r.headers["content-security-policy"]
    assert "script-src 'self' 'sha256-" in csp and "unsafe-eval" not in csp
    assert r.headers["x-content-type-options"] == "nosniff"
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/favicon.svg").status_code == 200


def test_config_and_samples(client):
    cfg = client.get("/api/config").json()
    assert cfg["demo"] is False and cfg["today"] == TODAY.isoformat()
    assert len(cfg["types"]) == 4 and "answer_entailed" in cfg["checks"]
    assert len(client.get("/api/samples").json()) == 3
    assert client.get("/api/health").json()["status"] == "ok"


def test_generate_from_sample_and_study(client):
    res = _make_deck(client)
    assert res["deck_id"] and len(res["accepted"]) == 8
    assert all(c["passed"] for q in res["accepted"] for c in q["checks"])
    assert all(q["reasons"] for q in res["rejected"])
    study = client.get(f"/api/study?deck={res['deck_id']}").json()
    assert len(study["cards"]) == 8
    card = study["cards"][0]
    r = client.post("/api/review", json={"question_id": card["id"], "correct": True})
    assert r.status_code == 200 and r.json()["card"]["interval"] == 1
    assert r.json()["progress"]["reviewed_today"] == 1
    r = client.post("/api/review", json={"question_id": study["cards"][1]["id"], "grade": "again"})
    assert r.json()["card"]["lapses"] == 1
    assert len(client.get("/api/study").json()["cards"]) == 6


def test_review_errors(client):
    assert client.post("/api/review", json={"question_id": 1}).status_code == 400
    assert client.post("/api/review", json={"question_id": 1, "grade": "meh"}).status_code == 400
    assert client.post("/api/review", json={"question_id": 999, "correct": True}).status_code == 404


def test_generate_from_text_and_file(client, photo):
    r = client.post("/api/generate", data={"text": photo, "count": "5", "types": "cloze,tf"})
    body = r.json()
    assert body["name"] == "Photosynthesis"
    assert {q["type"] for q in body["accepted"]} <= {"cloze", "tf"}
    files = {"file": ("my_notes.md", io.BytesIO(photo.encode()), "text/markdown")}
    r = client.post("/api/generate", data={"count": "4"}, files=files)
    assert r.status_code == 200 and r.json()["name"] == "my notes"


def test_generate_validation(client):
    assert client.post("/api/generate", data={"text": "too short"}).status_code == 400
    assert client.post("/api/generate", data={"sample": "nope"}).status_code == 400
    r = client.post("/api/generate", data={"sample": "photosynthesis", "types": "essay"})
    assert r.status_code == 400
    files = {"file": ("x.exe", io.BytesIO(b"x" * 200), "application/octet-stream")}
    assert client.post("/api/generate", files=files).status_code == 400


def test_generate_llm_not_configured(client, monkeypatch):
    monkeypatch.delenv("RECALL_LLM_BASE_URL", raising=False)
    r = client.post("/api/generate", data={"sample": "photosynthesis", "use_llm": "true"})
    assert r.status_code == 400 and "not configured" in r.json()["detail"]


def test_generate_without_saving(client):
    r = client.post(
        "/api/generate", data={"sample": "neural-networks", "count": "4", "save": "false"}
    )
    assert r.json()["deck_id"] is None
    assert client.get("/api/decks").json() == []


def test_decks_source_export_delete(client):
    res = _make_deck(client, "indian-constitution")
    did = res["deck_id"]
    decks = client.get("/api/decks").json()
    assert decks[0]["id"] == did and decks[0]["questions"] == 8
    d = client.get(f"/api/decks/{did}").json()
    assert "text" not in d and len(d["questions"]) == 8
    src = client.get(f"/api/decks/{did}/source").json()
    q = d["questions"][0]
    assert src["text"][q["source_start"] : q["source_end"]] == q["source_text"]
    csv_r = client.get(f"/api/decks/{did}/export.csv")
    assert csv_r.headers["content-type"].startswith("text/csv")
    assert "attachment" in csv_r.headers["content-disposition"]
    assert csv_r.text.startswith("#separator:Comma")
    assert client.get("/api/export.csv").status_code == 200
    assert client.delete(f"/api/decks/{did}").json() == {"deleted": True}
    assert client.get(f"/api/decks/{did}").status_code == 404
    assert client.delete(f"/api/decks/{did}").status_code == 404


def test_progress_empty(client):
    p = client.get("/api/progress").json()
    assert p["cards"] == 0 and p["accuracy"] is None and p["streak"] == 0


def test_demo_app(tmp_path, monkeypatch):
    from recall.server import demo_app

    monkeypatch.setenv("RECALL_HOME", str(tmp_path))
    c = TestClient(demo_app())
    assert c.get("/api/config").json()["demo"] is True
    assert len(c.get("/api/decks").json()) == 3
    assert c.get("/api/progress").json()["reviews"] > 0
    # Restarting demo mode starts from a fresh database.
    c2 = TestClient(demo_app())
    assert len(c2.get("/api/decks").json()) == 3
