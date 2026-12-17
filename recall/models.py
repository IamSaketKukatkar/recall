"""Core data types shared by the generator, verifier, store and API."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

QuestionType = Literal["mcq", "cloze", "short", "tf"]
QUESTION_TYPES: tuple[str, ...] = ("mcq", "cloze", "short", "tf")
TYPE_LABELS = {
    "mcq": "Multiple choice",
    "cloze": "Fill in the blank",
    "short": "Short answer",
    "tf": "True or false",
}

BLANK = "_____"


@dataclass
class Question:
    """A study question tied to the exact source span that proves its answer.

    ``source_start``/``source_end`` are character offsets into the document text. For true/false
    questions ``answer`` is ``"True"`` or ``"False"`` and ``prompt`` is the statement to judge.
    """

    type: str
    prompt: str
    answer: str
    source_start: int
    source_end: int
    source_text: str
    topic: str = "General"
    options: list[str] = field(default_factory=list)
    distractors: list[str] = field(default_factory=list)
    origin: str = "rules"
    answer_kind: str = "term"
    id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Question:
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class Check:
    """One verifier check result."""

    name: str
    passed: bool
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Verdict:
    """The verifier's decision for one question."""

    accepted: bool
    checks: list[Check]

    @property
    def reasons(self) -> list[str]:
        return [c.detail for c in self.checks if not c.passed]

    @property
    def failed(self) -> list[str]:
        return [c.name for c in self.checks if not c.passed]

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted": self.accepted,
            "checks": [c.to_dict() for c in self.checks],
            "reasons": self.reasons,
        }
