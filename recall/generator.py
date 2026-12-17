"""Offline, rule-based question generation.

1. Score sentences with TF-IDF (each sentence is a "document") and pick key sentences, spread
   across topics and skipping sentences that depend on context ("It ...", "This ...").
2. Pick an answer in each sentence: a date, year or number, an acronym, a proper noun, or a
   recurring technical term.
3. Build questions: fill-in-the-blank on the answer, multiple choice with distractors of the same
   kind taken from elsewhere in the document, true/false (verbatim, or with the answer swapped
   for a distractor), and short answer from definition patterns ("X is a ...", "... is called X").

Candidates are over-generated and then filtered by the verifier, so the generator never has the
last word on what a student sees.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from .models import BLANK, QUESTION_TYPES, Question
from .text import STOPWORDS, Sentence, content_stems, split_sentences, stem, words

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_DATE_RE = re.compile(rf"\b\d{{1,2}} (?:{MONTHS}) \d{{4}}\b")
_YEAR_RE = re.compile(r"(?<![\w.,-])(1[5-9]\d\d|20\d\d)(?![\w,]|\.\d)")
_NUM_RE = re.compile(r"(?<![\w.,-])(-?\d+(?:\.\d+)?)(st|nd|rd|th)?(?![\w.,]\d)")
_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'’-]*")
_CONTEXT_STARTS = (
    "it ",
    "this ",
    "these ",
    "they ",
    "those ",
    "its ",
    "that ",
    "such ",
    "he ",
    "she ",
    "the same ",
    "both ",
    "there ",
)
_CONNECTORS = {"of", "the", "and"}
_NP_OPENERS = {
    "the",
    "a",
    "an",
    "of",
    "in",
    "by",
    "called",
    "as",
    "and",
    "or",
    "from",
    "into",
    "with",
    "for",
    "on",
    "at",
    "its",
    "their",
    "each",
    "between",
    "inside",
    "than",
    "through",
    "about",
    "uses",
    "use",
    "using",
    "produce",
    "produces",
    "contains",
    "make",
    "build",
    "absorbs",
}
_OBJECT_WORDS = {
    "the",
    "a",
    "an",
    "its",
    "their",
    "his",
    "her",
    "them",
    "it",
    "off",
    "up",
    "out",
    "this",
    "that",
    "these",
    "those",
    "any",
}
_GENERIC = {
    "every",
    "other",
    "each",
    "first",
    "last",
    "many",
    "common",
    "typical",
    "small",
    "large",
    "single",
    "different",
    "same",
    "new",
    "high",
    "low",
    "most",
    "more",
    "less",
    "about",
    "around",
    "later",
    "early",
    "simple",
    "whole",
    "complete",
    "real",
    "overall",
    "main",
    "certain",
    "several",
    "good",
    "best",
    "nearly",
    "today",
    "year",
    "years",
    "time",
    "way",
    "part",
    "parts",
    "list",
    "words",
    "work",
    "number",
    "kind",
    "type",
    "example",
    "examples",
    "data",
    "sum",
    "result",
    "range",
    "case",
    "even",
    "respect",
    "built",
    "made",
    "held",
    "known",
    "found",
    "given",
    "taken",
    "seen",
    "done",
    "shown",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "half",
    "third",
    "instead",
}
_ADJ_SUFFIXES = ("al", "ic", "ive", "ous", "ar", "ent", "ant", "ary", "ible", "able")
_ADJ_WORDS = {"upper", "lower", "inner", "outer", "double", "mean", "deep", "hidden", "dark"}
_SPELLED = {
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "twelve": 12,
    "twenty": 20,
}


@dataclass(frozen=True)
class Term:
    text: str
    kind: str  # date | year | number | ordinal | acronym | proper | term
    start: int  # offset within the sentence
    end: int
    unit: str = ""
    score: float = 0.0


def _h(*parts: object) -> int:
    return int(hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _fmt_like(original: str, value: float) -> str:
    if "." in original:
        decimals = len(original.split(".")[1])
        return f"{value:.{decimals}f}"
    return str(round(value))


class Generator:
    """Generates candidate questions for one document. Deterministic for a given seed."""

    def __init__(self, document: str, seed: int = 0):
        self.text = document
        self.seed = seed
        self.sentences = split_sentences(document)
        self._stems = [content_stems(s.text) for s in self.sentences]
        n = max(1, len(self.sentences))
        df: Counter[str] = Counter()
        for st in self._stems:
            df.update(set(st))
        self.df = df
        self.idf = {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}
        self.terms = [self._extract_terms(s) for s in self.sentences]
        self._pool: dict[str, list[tuple[Term, Sentence]]] = defaultdict(list)
        for s, ts in zip(self.sentences, self.terms, strict=True):
            for t in ts:
                self._pool[self._pool_key(t)].append((t, s))

    # ----------------------------------------------------------- sentence scoring

    def sentence_score(self, i: int) -> float:
        stems = self._stems[i]
        if not stems:
            return 0.0
        tf = Counter(stems)
        score = sum((c / len(stems)) * self.idf[t] for t, c in tf.items())
        score *= min(1.0, len(stems) / 6)  # very short sentences carry little
        text = self.sentences[i].text.lower()
        if any(
            cue in text
            for cue in (
                " is called ",
                " known as ",
                " refers to ",
                " is the ",
                " are called ",
                " is a ",
            )
        ):
            score *= 1.15
        if self.terms[i] and self.terms[i][0].kind in ("date", "year", "number", "ordinal"):
            score *= 1.1
        return score

    def usable(self, s: Sentence) -> bool:
        n = len(words(s.text))
        low = s.text.lower()
        return (
            7 <= n <= 45
            and not s.text.endswith("?")
            and not low.startswith(_CONTEXT_STARTS)
            and bool(self.terms[s.index])
        )

    def key_sentences(self) -> list[Sentence]:
        """Usable sentences ranked by TF-IDF score, interleaved across topics."""
        ranked = sorted(
            (s for s in self.sentences if self.usable(s)),
            key=lambda s: (-self.sentence_score(s.index), s.index),
        )
        by_topic: dict[str, list[Sentence]] = defaultdict(list)
        for s in ranked:
            by_topic[s.topic].append(s)
        order = sorted(by_topic, key=lambda t: -self.sentence_score(by_topic[t][0].index))
        out: list[Sentence] = []
        while any(by_topic.values()):
            for t in order:
                if by_topic[t]:
                    out.append(by_topic[t].pop(0))
        return out

    # ----------------------------------------------------------- term extraction

    def _pool_key(self, t: Term) -> str:
        if t.kind in ("number",):
            return f"number:{stem(t.unit)}" if t.unit else "number:"
        if t.kind == "term":
            n = len(t.text.split())
            plural = t.text.split()[-1].lower().endswith("s")
            return f"term:{n}:{plural}"
        return t.kind

    def _extract_terms(self, s: Sentence) -> list[Term]:
        text = s.text
        found: list[Term] = []
        taken: list[tuple[int, int]] = []

        def free(a: int, b: int) -> bool:
            return all(b <= x or a >= y for x, y in taken)

        def add(t: Term) -> None:
            if free(t.start, t.end):
                found.append(t)
                taken.append((t.start, t.end))

        for m in _DATE_RE.finditer(text):
            add(Term(m.group(0), "date", m.start(), m.end(), score=3.0))
        for m in _YEAR_RE.finditer(text):
            add(Term(m.group(0), "year", m.start(), m.end(), score=2.6))
        for m in _NUM_RE.finditer(text):
            if m.group(2):
                add(Term(m.group(0), "ordinal", m.start(), m.end(), score=2.4))
                continue
            after = text[m.end() :]
            unit_m = re.match(r"\s+(degrees Celsius|[a-z][a-z-]+)", after)
            unit = unit_m.group(1) if unit_m and unit_m.group(1) not in STOPWORDS else ""
            label_m = re.search(r"\b([A-Z][a-z]+)\s+$", text[: m.start()])
            if not unit and label_m and m.start() > label_m.start():
                unit = label_m.group(1)  # "Article 21", "Part 3"
            add(Term(m.group(1), "number", m.start(1), m.end(1), unit=unit, score=2.5))
        for m in re.finditer(r"\b(" + "|".join(_SPELLED) + r")\b(?=\s+([a-z][a-z-]+))", text):
            unit = m.group(2)
            if unit not in STOPWORDS:
                add(Term(m.group(1), "number", m.start(1), m.end(1), unit=unit, score=2.2))

        tokens = list(_TOKEN_RE.finditer(text))
        # Acronyms and mixed-case technical names: ATP, NADPH, RuBisCO, ReLU, G3P, LSTMs.
        for k, m in enumerate(tokens):
            w = m.group(0)
            caps = sum(c.isupper() for c in w)
            if len(w) >= 2 and caps >= 2 and not w.isdigit() and (k > 0 or caps == len(w)):
                add(Term(w, "acronym", m.start(), m.end(), score=2.3))
        # Proper nouns: runs of capitalised words, allowing "of"/"the" inside a run.
        k = 0
        while k < len(tokens):
            w = tokens[k].group(0)
            if w[0].isupper() and not (k == 0 and w.lower() in STOPWORDS):
                j = k
                while j + 1 < len(tokens):
                    nxt = tokens[j + 1].group(0)
                    gap = text[tokens[j].end() : tokens[j + 1].start()]
                    if gap.strip(" .") or "\n" in gap:
                        break
                    if nxt[0].isupper() or (
                        nxt in _CONNECTORS
                        and j + 2 < len(tokens)
                        and tokens[j + 2].group(0)[0].isupper()
                    ):
                        j += 1
                    else:
                        break
                run = tokens[k : j + 1]
                while run and run[0].group(0).lower() in STOPWORDS:
                    run = run[1:]
                if run and (k > 0 or len(run) >= 2):
                    a, b = run[0].start(), run[-1].end()
                    phrase = text[a:b]
                    if len(phrase.split()) <= 5:
                        add(Term(phrase, "proper", a, b, score=2.0 + 0.1 * len(run)))
                k = j + 1
            else:
                k += 1
        # Technical terms: noun-phrase-like runs of lowercase content words that follow a
        # determiner or preposition (or open the sentence) and are not followed by an object.
        n_sent = max(1, len(self.sentences))
        k = 0
        while k < len(tokens):
            prev = tokens[k - 1].group(0).lower() if k else ""
            if k and prev not in _NP_OPENERS:
                k += 1
                continue
            j = k
            run = []
            while j < len(tokens):
                w = tokens[j].group(0)
                gap = text[tokens[j - 1].end() : tokens[j].start()] if j > k else " "
                if (
                    gap != " "
                    or not (w.islower() or (j == 0 and w[:1].isupper() and w[1:].islower()))
                    or w.lower() in STOPWORDS
                    or any(c.isdigit() for c in w)
                    or len(w) < 3
                ):
                    break
                run.append(tokens[j])
                j += 1
            while run and (run[0].group(0).lower() in _GENERIC or run[0].group(0).endswith("ly")):
                run = run[1:]
            nxt = tokens[j].group(0).lower() if j < len(tokens) else ""
            if len(run) > 1 and not self._is_compound(run):
                run = []
            if (
                len(run) == 1
                and run[0].group(0).lower().endswith("ing")
                and self.df.get(stem(run[0].group(0)), 1) < 2
            ):
                run = []
            if run and len(run) <= 3 and nxt not in _OBJECT_WORDS:
                last = run[-1].group(0).lower()
                stems = [stem(t.group(0)) for t in run]
                if (
                    last not in _GENERIC
                    and not last.endswith(("ly", "ed"))
                    and len(last) >= 4
                    and self.df.get(stem(last), 1) <= max(3, n_sent * 0.25)
                ):
                    a, b = run[0].start(), run[-1].end()
                    phrase = text[a:b]
                    if k == 0:
                        phrase = phrase[0].lower() + phrase[1:]
                    idf = sum(self.idf.get(st, 1.0) for st in stems) / len(stems)
                    recurring = len(re.findall(rf"\b{re.escape(phrase)}\b", self.text, re.I))
                    score = idf * 0.55 * (1.3 if recurring >= 2 else 1.0)
                    score *= 1.1 if len(run) > 1 else 1.0
                    add(Term(text[a:b], "term", a, b, score=score))
            k = max(j, k + 1)
        found.sort(key=lambda t: -t.score)
        return found

    def _is_compound(self, run) -> bool:
        """Keep a multi-word run only if it looks like a real compound term."""
        phrase = " ".join(t.group(0) for t in run)
        if len(re.findall(rf"\b{re.escape(phrase)}\b", self.text, re.IGNORECASE)) >= 2:
            return True
        first = run[0].group(0).lower()
        return "-" in first or first in _ADJ_WORDS or first.endswith(_ADJ_SUFFIXES)

    # ----------------------------------------------------------- distractors

    def distractors(self, term: Term, sentence: Sentence, k: int = 3) -> list[str]:
        """Same-kind terms from elsewhere in the document, then perturbations for numbers."""
        ans_stems = set(content_stems(term.text))
        sent_stems = set(content_stems(sentence.text))
        seen = {term.text.lower()}
        cands: list[tuple[float, str]] = []
        pool = self._pool.get(self._pool_key(term), [])
        if term.kind == "number" and not term.unit:
            pool = []  # a bare number elsewhere in the notes is rarely a plausible alternative
        for other, s in pool:
            o = other.text
            o_stems = set(content_stems(o))
            if o.lower() in seen or o_stems & ans_stems or o_stems <= sent_stems:
                continue
            seen.add(o.lower())
            same_topic = 0.0 if s.topic == sentence.topic else 1.0
            jitter = (_h(self.seed, o) % 1000) / 10000
            cands.append((same_topic - min(other.score, 3.0) / 3 + jitter, o))
        cands.sort()
        out = [self._fit_case(c, term) for _, c in cands]
        out += [p for p in self._perturb(term) if p.lower() not in seen and p not in out]
        return out[: max(k * 3, k)]

    @staticmethod
    def _fit_case(option: str, term: Term) -> str:
        """Match sentence-initial capitalisation of plain words to the slot being filled."""
        first = option.split(" ")[0]
        if sum(c.isupper() for c in first) > 1 or term.kind != "term":
            return option
        if term.start == 0:
            return option[0].upper() + option[1:]
        return option[0].lower() + option[1:] if first[1:].islower() else option

    def _perturb(self, term: Term) -> list[str]:
        t = term.text
        if term.kind == "date":
            day, month, year = t.split(" ")
            y = int(year)
            return [f"{day} {month} {y + d}" for d in (1, -2, 3)]
        if term.kind == "year":
            y = int(t)
            return [str(y + d) for d in (4, -3, 11, -9)]
        if term.kind == "ordinal":
            n = int(re.match(r"\d+", t).group(0))
            return [_ordinal(x) for x in (n + 2, max(1, n - 3), n + 7, n + 10) if x != n]
        if term.kind == "number":
            if t.lower() in _SPELLED:
                n = _SPELLED[t.lower()]
                spelled = {v: k for k, v in _SPELLED.items()}
                return [spelled[x] for x in (n * 2, n + 1, n - 1, n + 2) if x in spelled and x != n]
            v = float(t)
            if v == 0:
                return ["1", "-1", "10"]
            if abs(v) < 1:
                factors = (0.5, 1.5, 0.2, 0.4)
            elif abs(v) <= 12:
                return [_fmt_like(t, v + d) for d in (1, 2, -1, 3) if v + d != v]
            else:
                factors = (0.8, 1.2, 1.5, 0.6)
            vals = []
            for f in factors:
                s = _fmt_like(t, v * f)
                if s != t and s not in vals:
                    vals.append(s)
            return vals
        return []

    # ----------------------------------------------------------- question builders

    def _cloze_prompt(self, s: Sentence, term: Term) -> str:
        return (s.text[: term.start] + BLANK + s.text[term.end :]).strip()

    def _base(self, s: Sentence, qtype: str, prompt: str, answer: str, kind: str) -> Question:
        return Question(
            type=qtype,
            prompt=prompt,
            answer=answer,
            source_start=s.start,
            source_end=s.end,
            source_text=s.text,
            topic=s.topic,
            answer_kind=kind,
        )

    def cloze(self, s: Sentence, term: Term) -> Question:
        return self._base(s, "cloze", self._cloze_prompt(s, term), term.text, term.kind)

    def mcq(self, s: Sentence, term: Term, verifier=None) -> Question | None:
        q = self._base(s, "mcq", self._cloze_prompt(s, term), term.text, term.kind)
        picked: list[str] = []
        for d in self.distractors(term, s, k=3):
            if verifier is not None and verifier.variant_supported(q, d) is not None:
                continue
            picked.append(d)
            if len(picked) == 3:
                break
        if len(picked) < 3:
            return None
        q.distractors = picked
        opts = [term.text, *picked]
        opts.sort(key=lambda o: _h(self.seed, s.index, o))
        q.options = opts
        return q

    def true_false(self, s: Sentence, term: Term, verifier=None) -> Question:
        make_false = _h(self.seed, "tf", s.index) % 2 == 1
        if make_false:
            for d in self.distractors(term, s, k=3):
                stmt = s.text[: term.start] + d + s.text[term.end :]
                if verifier is not None and verifier.supporting_sentence(stmt, d) is not None:
                    continue
                q = self._base(s, "tf", stmt, "False", term.kind)
                q.distractors = [d]
                return q
        return self._base(s, "tf", s.text, "True", term.kind)

    _DEF_RE = re.compile(
        r"^(?:(?:An?|The)\s+)?(?P<term>[A-Za-z][\w() -]{1,40}?)\s+(?P<verb>is|are)\s+"
        r"(?P<art>an?|the)\s+(?P<defn>[^;]+?)\.?$"
    )
    _CALLED_RE = re.compile(
        r"^(?P<subj>(?:An?|The)\s[\w ,-]{3,80}?)\s+(?P<verb>is|are)\s+(?:called|known as|termed)"
        r"\s+(?:(?:an?|the)\s+)?(?P<term>[\w -]{2,40}?)\.?$"
    )

    def short_answer(self, s: Sentence) -> Question | None:
        text = s.text.strip()
        m = self._CALLED_RE.match(text)
        if m:
            subj = m.group("subj")
            subj = subj[0].lower() + subj[1:]
            prompt = f"What {m.group('verb')} {subj} called?"
            return self._base(s, "short", prompt, m.group("term").strip(), "term")
        m = self._DEF_RE.match(text)
        if not m:
            return None
        term = m.group("term").strip()
        if len(term.split()) > 4 or term.lower() in STOPWORDS:
            return None
        defn = re.split(r",\s*(?:and|which|while|but)\s|;", m.group("defn"))[0].strip()
        if len(defn.split()) < 3:
            return None
        prompt = f"What {m.group('verb')} {m.group('art')} {defn}?"
        return self._base(s, "short", prompt, term, "term")

    # ----------------------------------------------------------- candidate stream

    def candidates(self, types: tuple[str, ...] = QUESTION_TYPES, verifier=None):
        """Yield candidate questions in priority order, rotating through ``types``.

        Each key sentence offers its best answer term; when a type does not fit the sentence the
        next type is tried. The second-best term is offered too, so the verifier sees (and
        removes) the occasional leak or duplicate.
        """
        types = tuple(t for t in QUESTION_TYPES if t in types) or QUESTION_TYPES
        turn = 0
        for s in self.key_sentences():
            terms = self.terms[s.index][:2]
            for attempt in range(len(types)):
                qtype = types[(turn + attempt) % len(types)]
                made = list(self._make(qtype, s, terms, verifier))
                if made:
                    yield from made
                    turn += attempt + 1
                    break

    def _make(self, qtype: str, s: Sentence, terms: list[Term], verifier):
        if qtype == "short":
            q = self.short_answer(s)
            if q:
                yield q
            return
        for term in terms:
            if qtype == "cloze":
                yield self.cloze(s, term)
            elif qtype == "mcq":
                q = self.mcq(s, term, verifier)
                if q:
                    yield q
            elif qtype == "tf":
                yield self.true_false(s, term, verifier)


def generate_candidates(document: str, types=QUESTION_TYPES, seed: int = 0, verifier=None):
    return list(Generator(document, seed).candidates(tuple(types), verifier))
