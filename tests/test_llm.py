import io
import json
from unittest import mock

import pytest

from recall import llm
from recall.models import BLANK
from recall.pipeline import build_questions


def _reply(items):
    body = {
        "choices": [
            {"message": {"content": "Here you go:\n```json\n" + json.dumps(items) + "\n```"}}
        ]
    }
    return io.BytesIO(json.dumps(body).encode())


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


GOOD = {
    "type": "short",
    "prompt": "Where do the light-dependent reactions take place?",
    "answer": "thylakoid membranes",
    "source_quote": "The light-dependent reactions take place in the thylakoid membranes.",
}
INVENTED = {
    "type": "cloze",
    "prompt": "Chloroplasts contain their own ___.",
    "answer": "DNA",
    "source_quote": "Chloroplasts contain their own DNA.",
}
WRONG = {
    "type": "tf",
    "prompt": "The Calvin cycle needs light directly.",
    "answer": "true",
    "source_quote": "The Calvin cycle takes place in the stroma and does not need light directly.",
}


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("RECALL_LLM_BASE_URL", "http://llm.test/v1/")
    monkeypatch.setenv("RECALL_LLM_MODEL", "m")
    monkeypatch.setenv("RECALL_LLM_API_KEY", "k")


def test_from_env_requires_config(monkeypatch):
    monkeypatch.delenv("RECALL_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("RECALL_LLM_MODEL", raising=False)
    assert not llm.llm_available()
    with pytest.raises(RuntimeError, match="Optional LLM is not configured"):
        llm.LLMClient.from_env()


def test_chat_request_shape(env):
    captured = {}

    def fake(req, timeout):
        captured["url"] = req.full_url
        captured["auth"] = req.get_header("Authorization")
        captured["body"] = json.loads(req.data)
        return _Resp(_reply([]).getvalue())

    with mock.patch("urllib.request.urlopen", fake):
        out = llm.LLMClient.from_env().chat("sys", "user")
    assert captured["url"] == "http://llm.test/v1/chat/completions"
    assert captured["auth"] == "Bearer k"
    assert captured["body"]["model"] == "m"
    assert out.startswith("Here you go")


def test_parse_items_tolerates_noise():
    assert llm.parse_items("no json here") == []
    assert llm.parse_items("[not json]") == []
    assert llm.parse_items('x [{"a": 1}, 3] y') == [{"a": 1}]


def test_to_question_anchors_and_normalises(photo):
    q = llm.to_question(GOOD, photo)
    assert q.origin == "llm" and q.source_start >= 0 and q.topic == "Light-dependent reactions"
    q2 = llm.to_question(INVENTED, photo)
    assert q2.source_start == -1 and BLANK in q2.prompt
    assert llm.to_question(WRONG, photo).answer == "True"
    assert llm.to_question({"type": "essay"}, photo) is None


def test_llm_questions_go_through_verifier(env, photo):
    with mock.patch(
        "urllib.request.urlopen",
        lambda req, timeout: _Resp(_reply([GOOD, INVENTED, WRONG]).getvalue()),
    ):
        res = build_questions(photo, count=6, use_llm=True)
    origins = [q.origin for q in res.accepted]
    assert "llm" in origins
    rejected_llm = [(q, v) for q, v in res.rejected if q.origin == "llm"]
    assert len(rejected_llm) == 2
    assert {v.failed[0] for _, v in rejected_llm} == {"citation", "answer_entailed"}


def test_llm_failure_falls_back_to_rules(env, photo):
    def boom(req, timeout):
        raise OSError("connection refused")

    with mock.patch("urllib.request.urlopen", boom):
        res = build_questions(photo, count=4, use_llm=True)
    assert "connection refused" in res.llm_error
    assert len(res.accepted) == 4 and all(q.origin == "rules" for q in res.accepted)


def test_chunks():
    text = "\n\n".join(["p" * 100] * 10)
    chunks = llm._chunks(text, size=250)
    assert len(chunks) > 1 and "".join(chunks).count("p") == 1000
