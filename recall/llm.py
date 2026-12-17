"""Optional LLM question writer for any OpenAI-compatible chat completions endpoint.

Uses only the standard library. Nothing is sent anywhere unless ``RECALL_LLM_BASE_URL`` and
``RECALL_LLM_MODEL`` are set and the caller asks for LLM generation. Every question the LLM
writes goes through the same verifier as the rule-based ones.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from dataclasses import dataclass

from .models import BLANK, Question
from .text import find_span, split_sentences

SYSTEM_PROMPT = (
    "You write study questions for students. Use ONLY facts stated in the notes. "
    "For every question, copy the single sentence from the notes that proves the answer, "
    "word for word, into source_quote. Wrong options must be plausible but clearly false "
    "according to the notes. Never put the answer in the question. Reply with a JSON array only."
)

USER_TEMPLATE = """Write {n} questions from the notes below. Mix these types: {types}.

Each item is an object with:
- "type": "mcq" | "cloze" | "short" | "tf"
- "prompt": the question. For "cloze" include exactly one blank written as {blank}. For "tf" \
write a statement.
- "answer": a short answer (1-6 words). For "tf" use "True" or "False".
- "options": for "mcq" only, 4 options including the answer.
- "source_quote": the exact sentence from the notes that proves the answer.

NOTES:
{notes}
"""


@dataclass
class LLMClient:
    base_url: str
    model: str
    api_key: str = ""
    timeout: float = 120.0

    @classmethod
    def from_env(cls) -> LLMClient:
        base_url = os.environ.get("RECALL_LLM_BASE_URL", "").rstrip("/")
        model = os.environ.get("RECALL_LLM_MODEL", "")
        if not base_url or not model:
            raise RuntimeError(
                "Optional LLM is not configured: set RECALL_LLM_BASE_URL and RECALL_LLM_MODEL."
            )
        return cls(base_url, model, os.environ.get("RECALL_LLM_API_KEY", ""))

    def chat(self, system: str, user: str, max_tokens: int = 2000) -> str:
        body = {
            "model": self.model,
            "temperature": 0.2,
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions", json.dumps(body).encode(), headers, method="POST"
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read())
        return (data["choices"][0]["message"]["content"] or "").strip()


def llm_available() -> bool:
    return bool(os.environ.get("RECALL_LLM_BASE_URL") and os.environ.get("RECALL_LLM_MODEL"))


def _chunks(text: str, size: int = 6000) -> list[str]:
    paras = re.split(r"\n\s*\n", text)
    out, cur = [], ""
    for p in paras:
        if cur and len(cur) + len(p) > size:
            out.append(cur)
            cur = ""
        cur = f"{cur}\n\n{p}" if cur else p
    if cur.strip():
        out.append(cur)
    return out


def parse_items(reply: str) -> list[dict]:
    """Extract the JSON array from a model reply, tolerating code fences and chatter."""
    start, end = reply.find("["), reply.rfind("]")
    if start < 0 or end <= start:
        return []
    try:
        data = json.loads(reply[start : end + 1])
    except json.JSONDecodeError:
        return []
    return [d for d in data if isinstance(d, dict)]


def to_question(item: dict, document: str) -> Question | None:
    """Turn one model item into a Question, anchoring its quote in the document if possible."""
    qtype = str(item.get("type", "")).lower().strip()
    if qtype not in ("mcq", "cloze", "short", "tf"):
        return None
    prompt = str(item.get("prompt") or item.get("question") or "").strip()
    answer = str(item.get("answer", "")).strip()
    if qtype == "tf":
        answer = "True" if answer.lower() in ("true", "t", "yes") else "False"
    prompt = re.sub(r"_{3,}", BLANK, prompt)
    quote = str(item.get("source_quote", "")).strip()
    span = find_span(document, quote) if quote else None
    topic = "General"
    if span:
        for s in split_sentences(document):
            if s.start <= span[0] < s.end or span[0] <= s.start < span[1]:
                topic = s.topic
                break
    options = [str(o).strip() for o in item.get("options", []) or [] if str(o).strip()]
    q = Question(
        type=qtype,
        prompt=prompt,
        answer=answer,
        source_start=span[0] if span else -1,
        source_end=span[1] if span else -1,
        source_text=document[span[0] : span[1]] if span else quote,
        topic=topic,
        options=options if qtype == "mcq" else [],
        distractors=[o for o in options if o.lower() != answer.lower()] if qtype == "mcq" else [],
        origin="llm",
    )
    return q


def llm_candidates(
    document: str, n: int, types: tuple[str, ...], client: LLMClient | None = None
) -> list[Question]:
    client = client or LLMClient.from_env()
    chunks = _chunks(document)
    per_chunk = max(2, -(-n // len(chunks)))
    out: list[Question] = []
    for chunk in chunks:
        reply = client.chat(
            SYSTEM_PROMPT,
            USER_TEMPLATE.format(n=per_chunk, types=", ".join(types), blank=BLANK, notes=chunk),
        )
        for item in parse_items(reply):
            q = to_question(item, document)
            if q is not None:
                out.append(q)
    return out
