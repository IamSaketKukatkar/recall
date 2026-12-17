"""The verifier: every question must be provable from the sentence it cites.

All checks are rule-based and deterministic, so every rejection comes with a reason a student
(or a reviewer) can check by hand. A question is accepted only if every check passes.

Checks, in the order they are reported:

``well_formed``
    Prompt, answer and options have the right shape for the question type.
``citation``
    The cited text really occurs in the document (re-anchored if the offsets drifted) and is no
    longer than a few sentences.
``answer_entailed``
    The answer's content words and numbers occur in the cited span, the question restates the
    span (content-word coverage), numbers and negation agree, and for fill-in-the-blank prompts
    the answer sits in the same slot of the source sentence. True/false statements must be
    supported (True) or contradicted (False) by the span.
``distractors_unsupported``
    No wrong option is supported by any sentence of the document.
``not_trivial``
    The answer cannot be read off the question itself, and the correct option does not stand
    out by length or by echoing the question.
``not_duplicate``
    The question does not test the same fact as one already accepted.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import BLANK, Check, Question, Verdict
from .text import (
    QUESTION_WORDS,
    Sentence,
    content_stems,
    find_span,
    has_negation,
    normalize_space,
    numbers,
    split_sentences,
    stem,
    words,
)

CHECK_NAMES = (
    "well_formed",
    "citation",
    "answer_entailed",
    "distractors_unsupported",
    "not_trivial",
    "not_duplicate",
)
CHECK_LABELS = {
    "well_formed": "Well formed",
    "citation": "Citation found in source",
    "answer_entailed": "Answer entailed by citation",
    "distractors_unsupported": "Distractors not supported",
    "not_trivial": "Not answerable from wording",
    "not_duplicate": "Not a duplicate",
}


@dataclass
class Thresholds:
    """Tunable cut-offs. The defaults are the values used for every number in the README."""

    restate_coverage: float = 0.8  # blank prompts and true statements must restate the span
    tf_coverage: float = 0.9  # a True statement must restate (almost) every content word
    question_coverage: float = 0.5  # natural questions (prompt + answer) vs the span
    answer_coverage: float = 0.75  # share of answer content words found in the span
    false_min_coverage: float = 0.5  # a False statement must still be about its span
    distractor_support: float = 0.85  # a variant this well covered by a sentence is "supported"
    duplicate_jaccard: float = 0.8
    max_citation_chars: int = 600
    max_answer_words: int = 8


def norm(text: str) -> str:
    return " ".join(words(text))


def statement_of(q: Question, answer: str | None = None) -> str:
    """The declarative claim a question makes, with ``answer`` (default: the key) filled in."""
    fill = q.answer if answer is None else answer
    if q.type == "tf":
        return q.prompt
    if BLANK in q.prompt:
        return q.prompt.replace(BLANK, fill, 1)
    return f"{q.prompt} {fill}"


def _stems(text: str) -> set[str]:
    return set(content_stems(text, QUESTION_WORDS))


def coverage(statement: str, span: str) -> tuple[float, list[str]]:
    """Share of the statement's content stems found in the span, and the missing words."""
    st = _stems(statement)
    if not st:
        return 0.0, []
    sp = set(content_stems(span))
    missing = sorted(st - sp)
    return 1 - len(missing) / len(st), missing


def _slot_match(prompt: str, answer: str, span: str, loose: bool = False) -> bool:
    """True if ``answer`` sits in the span between the words that surround the blank.

    ``loose`` accepts a match on either side of the blank (used when asking whether a wrong
    option might also be right, where erring towards "supported" is the safe direction).
    """
    left, right = prompt.split(BLANK, 1)
    lw = [stem(w) for w in words(left)][-2:]
    rw = [stem(w) for w in words(right)][:2]
    sw = [stem(w) for w in words(span)]
    aw = [stem(w) for w in words(answer)]
    if not aw:
        return False
    n = len(aw)
    for i in range(len(sw) - n + 1):
        if sw[i : i + n] != aw:
            continue
        left_ok = not lw or sw[max(0, i - len(lw)) : i][-1:] == lw[-1:]
        right_ok = not rw or sw[i + n : i + n + 1] == rw[:1]
        if (left_ok or right_ok) if loose else (left_ok and right_ok):
            return True
    return False


@dataclass
class _Support:
    supported: bool
    coverage: float
    missing: list[str] = field(default_factory=list)
    missing_numbers: list[str] = field(default_factory=list)
    polarity_clash: bool = False


class Verifier:
    """Checks questions against one document. Keeps state for duplicate detection."""

    def __init__(
        self,
        document: str,
        thresholds: Thresholds | None = None,
        disabled: frozenset[str] | set[str] = frozenset(),
    ):
        self.text = document
        self.t = thresholds or Thresholds()
        self.disabled = frozenset(disabled)  # check names to skip (used for ablations)
        self.sentences: list[Sentence] = split_sentences(document)
        self._accepted: list[tuple[set[str], tuple[str, str]]] = []

    # ------------------------------------------------------------------ helpers

    def _support(
        self, statement: str, span: str, threshold: float, strict_polarity: bool
    ) -> _Support:
        cov, missing = coverage(statement, span)
        miss_nums = sorted(numbers(statement) - numbers(span))
        neg_s, neg_p = has_negation(statement), has_negation(span)
        clash = (neg_s and not neg_p) or (strict_polarity and neg_p and not neg_s)
        ok = cov >= threshold and not miss_nums and not clash
        return _Support(ok, cov, missing, miss_nums, clash)

    def supporting_sentence(self, statement: str, must_contain: str = "") -> Sentence | None:
        """A document sentence that supports ``statement`` (and contains ``must_contain``).

        Uses the same bar as a True statement, so "True" and "supported elsewhere" agree.
        """
        need = set(content_stems(must_contain))
        need_nums = numbers(must_contain)
        for s in self.sentences:
            sp = set(content_stems(s.text))
            if need and not need <= sp:
                continue
            if need_nums and not need_nums <= numbers(s.text):
                continue
            if self._support(statement, s.text, self.t.tf_coverage, True).supported:
                return s
        return None

    def variant_supported(self, q: Question, option: str) -> Sentence | None:
        """Is the claim made by putting ``option`` in place of the answer supported anywhere?"""
        statement = statement_of(q, option)
        for s in self.sentences:
            if not set(content_stems(option)) <= set(content_stems(s.text)):
                continue
            if numbers(option) - numbers(s.text):
                continue
            sup = self._support(statement, s.text, self.t.distractor_support, BLANK in q.prompt)
            if not sup.supported:
                continue
            if BLANK in q.prompt and not _slot_match(q.prompt, option, s.text, loose=True):
                continue
            return s
        return None

    def anchor(self, q: Question) -> tuple[int, int] | None:
        """Return valid offsets for the citation, re-anchoring if they drifted."""
        if 0 <= q.source_start < q.source_end <= len(self.text) and normalize_space(
            self.text[q.source_start : q.source_end]
        ) == normalize_space(q.source_text):
            return q.source_start, q.source_end
        return find_span(self.text, q.source_text)

    # ------------------------------------------------------------------ checks

    def _well_formed(self, q: Question) -> Check:
        problems = []
        if len(words(q.prompt)) < 3:
            problems.append("prompt is too short")
        if not q.answer.strip():
            problems.append("answer is empty")
        if q.type not in ("mcq", "cloze", "short", "tf"):
            problems.append(f"unknown type '{q.type}'")
        if q.type == "cloze" and q.prompt.count(BLANK) != 1:
            problems.append("fill-in-the-blank prompt needs exactly one blank")
        if q.type in ("mcq", "cloze", "short") and len(words(q.answer)) > self.t.max_answer_words:
            problems.append(f"answer is longer than {self.t.max_answer_words} words")
        if q.type == "tf" and q.answer not in ("True", "False"):
            problems.append("true/false answer must be True or False")
        if q.type == "mcq":
            opts = [norm(o) for o in q.options]
            if len(opts) < 4:
                problems.append("multiple choice needs at least 4 options")
            if opts.count(norm(q.answer)) != 1:
                problems.append("the answer must appear exactly once among the options")
            if len(set(opts)) != len(opts):
                problems.append("options repeat")
        return Check("well_formed", not problems, "; ".join(problems).capitalize())

    def _citation(self, q: Question) -> Check:
        if not q.source_text.strip():
            return Check("citation", False, "No source sentence is cited")
        span = self.anchor(q)
        if span is None:
            return Check("citation", False, "The cited text does not appear in the document")
        if span[1] - span[0] > self.t.max_citation_chars:
            return Check("citation", False, "The citation is too broad to prove a single fact")
        q.source_start, q.source_end = span
        q.source_text = self.text[span[0] : span[1]]
        return Check("citation", True)

    def _entailed(self, q: Question, span: str) -> Check:
        if q.type == "tf":
            return self._entailed_tf(q, span)
        ans_stems = set(content_stems(q.answer))
        if not ans_stems:
            return Check("answer_entailed", False, "The answer has no content words to check")
        span_stems = set(content_stems(span))
        missing_ans = sorted(ans_stems - span_stems)
        if 1 - len(missing_ans) / len(ans_stems) < self.t.answer_coverage:
            return Check(
                "answer_entailed",
                False,
                f"The answer is not in the cited sentence (missing: {', '.join(missing_ans)})",
            )
        miss_nums = sorted(numbers(q.answer) - numbers(span))
        if miss_nums:
            return Check(
                "answer_entailed", False, f"The answer's number {miss_nums[0]} is not in the source"
            )
        blank = BLANK in q.prompt
        threshold = self.t.restate_coverage if blank else self.t.question_coverage
        sup = self._support(statement_of(q), span, threshold, strict_polarity=blank)
        if sup.missing_numbers:
            return Check(
                "answer_entailed",
                False,
                f"The question uses {sup.missing_numbers[0]}, which the source does not",
            )
        if sup.polarity_clash:
            return Check(
                "answer_entailed", False, "The question flips the negation in the source sentence"
            )
        if not sup.supported:
            return Check(
                "answer_entailed",
                False,
                f"The question is not grounded in the cited sentence "
                f"({sup.coverage:.0%} of its words; missing: {', '.join(sup.missing[:4])})",
            )
        if blank and not _slot_match(q.prompt, q.answer, span):
            return Check(
                "answer_entailed",
                False,
                "The answer appears in the source, but not in the position the blank asks about",
            )
        return Check("answer_entailed", True)

    def _entailed_tf(self, q: Question, span: str) -> Check:
        sup = self._support(q.prompt, span, self.t.tf_coverage, strict_polarity=True)
        if q.answer == "True":
            if sup.supported:
                return Check("answer_entailed", True)
            if sup.missing_numbers:
                why = f"uses {sup.missing_numbers[0]}, which the source does not"
            elif sup.polarity_clash:
                why = "flips the negation in the source"
            else:
                why = f"adds words the source does not support: {', '.join(sup.missing[:4])}"
            return Check("answer_entailed", False, f"Statement marked True {why}")
        # Marked False: the span must be about the same thing and contradict it.
        if sup.supported:
            return Check(
                "answer_entailed", False, "Statement marked False is supported by its source"
            )
        if sup.coverage < self.t.false_min_coverage:
            return Check(
                "answer_entailed",
                False,
                "Statement marked False is not about the cited sentence, "
                "so nothing proves it false",
            )
        other = self.supporting_sentence(q.prompt)
        if other is not None:
            return Check(
                "answer_entailed",
                False,
                f"Statement marked False is supported elsewhere: “{other.text}”",
            )
        return Check("answer_entailed", True)

    def _distractors(self, q: Question) -> Check:
        if q.type != "mcq":
            return Check("distractors_unsupported", True)
        key = norm(q.answer)
        problems = []
        for opt in q.options:
            if norm(opt) == key:
                continue
            o_stems = set(content_stems(opt))
            if o_stems and o_stems == set(content_stems(q.answer)):
                problems.append(f"“{opt}” means the same as the answer")
                continue
            hit = self.variant_supported(q, opt)
            if hit is not None:
                problems.append(f"“{opt}” is also supported by: “{hit.text}”")
        return Check("distractors_unsupported", not problems, "; ".join(problems))

    def _trivial(self, q: Question) -> Check:
        if q.type == "tf":
            if len(_stems(q.prompt)) < 3:
                return Check("not_trivial", False, "The statement is too short to test anything")
            return Check("not_trivial", True)
        prompt = q.prompt.replace(BLANK, " ")
        p_stems = set(content_stems(prompt))
        a_stems = set(content_stems(q.answer))
        if a_stems:
            leaked = a_stems & p_stems
            if len(leaked) == len(a_stems) or (
                len(a_stems) >= 3 and len(leaked) / len(a_stems) >= 2 / 3
            ):
                return Check(
                    "not_trivial", False, "The answer can be read from the question wording"
                )
        if q.type == "mcq":
            others = [o for o in q.options if norm(o) != norm(q.answer)]
            if others:
                longest = max(len(o) for o in others)
                if len(words(q.answer)) >= 4 and len(q.answer) > 2 * longest:
                    return Check(
                        "not_trivial", False, "The correct option stands out by its length"
                    )
                echo = bool(a_stems & p_stems)
                if echo and not any(set(content_stems(o)) & p_stems for o in others):
                    return Check(
                        "not_trivial",
                        False,
                        "Only the correct option repeats words from the question",
                    )
        return Check("not_trivial", True)

    def _fact_key(self, q: Question) -> tuple[str, str]:
        answer = "tf" if q.type == "tf" else norm(q.answer)
        return (normalize_space(q.source_text).lower(), answer)

    def _fact_stems(self, q: Question) -> set[str]:
        stmt = q.prompt if q.type == "tf" and q.answer == "True" else statement_of(q)
        if q.type == "tf" and q.answer == "False":
            stmt = q.prompt + " false"
        return _stems(stmt)

    def _duplicate(self, q: Question) -> Check:
        key, fstems = self._fact_key(q), self._fact_stems(q)
        for other_stems, other_key in self._accepted:
            if other_key == key:
                return Check("not_duplicate", False, "Tests the same fact as an earlier question")
            inter = len(fstems & other_stems)
            union = len(fstems | other_stems) or 1
            if inter / union >= self.t.duplicate_jaccard:
                return Check("not_duplicate", False, "Near-duplicate of an earlier question")
        return Check("not_duplicate", True)

    # ------------------------------------------------------------------ public API

    def verify(self, q: Question, *, record: bool = True) -> Verdict:
        """Run every check. Accepted questions are remembered for duplicate detection."""
        checks = [self._well_formed(q), self._citation(q)]
        span = q.source_text if checks[1].passed else ""
        if checks[1].passed:
            checks.append(self._entailed(q, span))
        else:
            checks.append(Check("answer_entailed", False, "Cannot be checked without a citation"))
        checks.append(self._distractors(q))
        checks.append(self._trivial(q))
        if all(c.passed or c.name in self.disabled for c in checks):
            checks.append(self._duplicate(q))
        else:
            checks.append(Check("not_duplicate", True, "Not checked (already rejected)"))
        for c in checks:
            if c.name in self.disabled and not c.passed:
                c.passed, c.detail = True, f"Skipped (disabled): {c.detail}"
        accepted = all(c.passed for c in checks)
        if accepted and record:
            self._accepted.append((self._fact_stems(q), self._fact_key(q)))
        return Verdict(accepted, checks)

    def reset(self) -> None:
        self._accepted.clear()


def verify_all(document: str, questions: list[Question]) -> list[tuple[Question, Verdict]]:
    v = Verifier(document)
    return [(q, v.verify(q)) for q in questions]
