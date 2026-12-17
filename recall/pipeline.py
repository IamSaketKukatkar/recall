"""Generate, verify and select questions for one document."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from .generator import Generator
from .llm import LLMClient, llm_candidates
from .models import QUESTION_TYPES, Question, Verdict
from .verifier import Verifier


@dataclass
class BuildResult:
    accepted: list[Question]
    rejected: list[tuple[Question, Verdict]]
    verdicts: list[Verdict] = field(default_factory=list)
    llm_error: str = ""

    def stats(self) -> dict:
        reasons: Counter[str] = Counter()
        for _, v in self.rejected:
            for name in v.failed:
                reasons[name] += 1
        return {
            "accepted": len(self.accepted),
            "rejected": len(self.rejected),
            "by_type": dict(Counter(q.type for q in self.accepted)),
            "by_origin": dict(Counter(q.origin for q in self.accepted)),
            "rejection_reasons": dict(reasons),
        }


def build_questions(
    text: str,
    count: int = 12,
    types: tuple[str, ...] | list[str] = QUESTION_TYPES,
    use_llm: bool = False,
    seed: int = 0,
    client: LLMClient | None = None,
) -> BuildResult:
    """Return up to ``count`` verified questions, balanced across ``types``.

    Candidates come from the optional LLM first (if requested), then from the rule-based
    generator. Every candidate goes through the same verifier; generation stops once each type
    has its share (or the candidates run out).
    """
    types = tuple(t for t in QUESTION_TYPES if t in types) or QUESTION_TYPES
    verifier = Verifier(text)
    quota = {
        t: count // len(types) + (1 if i < count % len(types) else 0) for i, t in enumerate(types)
    }
    accepted: list[Question] = []
    rejected: list[tuple[Question, Verdict]] = []
    verdicts: list[Verdict] = []
    llm_error = ""

    streams = []
    if use_llm:
        try:
            streams.append(iter(llm_candidates(text, count, types, client)))
        except Exception as exc:  # network, auth or parse errors fall back to rules
            llm_error = f"{type(exc).__name__}: {exc}"
    streams.append(Generator(text, seed).candidates(types, verifier))
    overflow: list[Question] = []

    def full() -> bool:
        return len(accepted) >= count

    for stream in streams:
        for q in stream:
            if full():
                break
            if q.type not in types:
                continue
            if sum(1 for a in accepted if a.type == q.type) >= quota[q.type]:
                # Keep a few spare candidates in case another type runs dry.
                overflow.append(q)
                continue
            verdict = verifier.verify(q)
            if verdict.accepted:
                accepted.append(q)
                verdicts.append(verdict)
            else:
                rejected.append((q, verdict))
    for q in overflow:
        if full():
            break
        verdict = verifier.verify(q)
        if verdict.accepted:
            accepted.append(q)
            verdicts.append(verdict)
        else:
            rejected.append((q, verdict))
    pairs = sorted(zip(accepted, verdicts, strict=True), key=lambda p: p[0].source_start)
    return BuildResult([p[0] for p in pairs], rejected, [p[1] for p in pairs], llm_error=llm_error)
