"""Text utilities: sentence splitting with offsets, tokens, light stemming, numbers, negation."""

from __future__ import annotations

import re
from dataclasses import dataclass

STOPWORDS = frozenset(
    [
        "a",
        "about",
        "above",
        "after",
        "again",
        "against",
        "all",
        "also",
        "am",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "because",
        "been",
        "before",
        "being",
        "below",
        "between",
        "both",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "doing",
        "down",
        "during",
        "each",
        "either",
        "few",
        "for",
        "from",
        "further",
        "had",
        "has",
        "have",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "herself",
        "him",
        "himself",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "itself",
        "just",
        "me",
        "more",
        "most",
        "my",
        "myself",
        "nor",
        "of",
        "off",
        "on",
        "once",
        "only",
        "or",
        "other",
        "our",
        "ours",
        "ourselves",
        "out",
        "over",
        "own",
        "same",
        "she",
        "should",
        "so",
        "some",
        "such",
        "than",
        "that",
        "the",
        "their",
        "theirs",
        "them",
        "themselves",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "too",
        "under",
        "until",
        "up",
        "upon",
        "very",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "yours",
        "yourself",
        "yourselves",
        "us",
        "one's",
        "its",
        "may",
        "might",
        "must",
        "shall",
        "often",
        "usually",
        "sometimes",
        "called",
        "known",
    ]
)

# Words that only frame a question and say nothing about the fact being tested.
QUESTION_WORDS = frozenset(
    [
        "fill",
        "blank",
        "according",
        "notes",
        "text",
        "chapter",
        "passage",
        "source",
        "following",
        "statement",
        "true",
        "false",
        "which",
        "what",
        "who",
        "whom",
        "whose",
        "when",
        "where",
        "why",
        "how",
        "many",
        "much",
        "term",
        "describes",
        "described",
        "matches",
        "description",
        "answer",
        "word",
        "phrase",
        "name",
        "give",
        "state",
        "identify",
        "best",
        "complete",
        "completes",
        "correct",
        "option",
    ]
)

NEGATIONS = frozenset(
    {
        "not",
        "no",
        "never",
        "cannot",
        "can't",
        "isn't",
        "aren't",
        "doesn't",
        "don't",
        "without",
        "unlike",
        "neither",
        "nor",
        "none",
        "won't",
        "wasn't",
        "weren't",
    }
)

NUMBER_WORDS = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
    "eleven": "11",
    "twelve": "12",
    "fifteen": "15",
    "twenty": "20",
    "thirty": "30",
    "forty": "40",
    "fifty": "50",
    "hundred": "100",
    "half": "0.5",
}

ABBREVIATIONS = frozenset(
    {"dr", "mr", "mrs", "ms", "prof", "st", "no", "art", "vs", "etc", "fig", "e.g", "i.e", "approx"}
)

_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:[-'’.][A-Za-z0-9]+)*")
_NUM_RE = re.compile(r"(?<![\w.])-?\d+(?:[.,]\d+)*(?:st|nd|rd|th)?(?![\w])")
_SPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class Sentence:
    """A sentence with character offsets into its source document."""

    index: int
    start: int
    end: int
    text: str
    topic: str


def normalize_space(text: str) -> str:
    return _SPACE_RE.sub(" ", text).strip()


def words(text: str) -> list[str]:
    """Lowercased word tokens, keeping hyphenated words and decimals together."""
    return [w.lower().replace("’", "'") for w in _WORD_RE.findall(text)]


def stem(word: str) -> str:
    """A deliberately small suffix stripper: enough to match plural and tense variants."""
    w = word.lower()
    if w in NUMBER_WORDS:
        return NUMBER_WORDS[w]
    if len(w) <= 3 or w[0].isdigit():
        return w
    for suffix, repl in (("ies", "y"), ("sses", "ss"), ("ing", ""), ("ed", ""), ("es", "")):
        if w.endswith(suffix) and len(w) - len(suffix) >= 3:
            base = w[: -len(suffix)] + repl
            if suffix == "es" and not base.endswith(("s", "x", "z", "ch", "sh")):
                return w[:-1]
            return base
    if w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def content_words(text: str, extra_stop: frozenset[str] = frozenset()) -> list[str]:
    """Non-stopword tokens (numbers always kept), not stemmed."""
    out = []
    for w in words(text):
        if (
            w in NUMBER_WORDS
            or any(c.isdigit() for c in w)
            or (w not in STOPWORDS and w not in extra_stop and w not in NEGATIONS and len(w) > 1)
        ):
            out.append(w)
    return out


def content_stems(text: str, extra_stop: frozenset[str] = frozenset()) -> list[str]:
    return [stem(w) for w in content_words(text, extra_stop)]


def numbers(text: str) -> set[str]:
    """Numbers in a text, normalized (commas and ordinal suffixes dropped, words mapped)."""
    found = set()
    for m in _NUM_RE.finditer(text):
        found.add(re.sub(r"(st|nd|rd|th)$", "", m.group(0).replace(",", "")))
    for w in words(text):
        if w in NUMBER_WORDS:
            found.add(NUMBER_WORDS[w])
    return found


def has_negation(text: str) -> bool:
    return any(w in NEGATIONS or w.endswith("n't") for w in words(text))


def jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def _is_heading(line: str) -> str | None:
    stripped = line.strip()
    if stripped.startswith("#"):
        return stripped.lstrip("#").strip()
    return None


def _sentence_ends(paragraph: str) -> list[int]:
    """End offsets (exclusive) of sentences within one paragraph."""
    ends: list[int] = []
    for m in re.finditer(r"[.!?][\"'”’)]*(?=\s+[\"'“‘(]?[A-Z0-9]|\s*$)", paragraph):
        end = m.end()
        before = paragraph[: m.start()]
        token = re.search(r"(?:^|[\s(\"'“])([\w.]+)$", before)
        prev = token.group(1) if token else ""
        if paragraph[m.start()] == "." and (
            prev.lower().rstrip(".") in ABBREVIATIONS
            or re.fullmatch(r"(?:[A-Z]\.)*[A-Z]", prev) is not None
        ):
            continue  # "Dr." or an initial such as "B." in "B. R. Ambedkar"
        ends.append(end)
    if not ends or ends[-1] < len(paragraph.rstrip()):
        ends.append(len(paragraph.rstrip()))
    return ends


def split_sentences(text: str) -> list[Sentence]:
    """Split a document into sentences, tracking Markdown headings as topics.

    Headings (lines starting with ``#``) become the topic for the sentences that follow and are
    never returned as sentences. Bullet lines are treated as their own paragraphs.
    """
    sentences: list[Sentence] = []
    topic = "General"
    title_seen = False
    pos = 0
    for raw_line in text.splitlines(keepends=True):
        line_start = pos
        pos += len(raw_line)
        heading = _is_heading(raw_line)
        if heading is not None:
            if raw_line.lstrip().startswith("# ") and not title_seen:
                title_seen = True
                topic = heading
            else:
                topic = heading
            continue
        stripped = raw_line.strip()
        if not stripped:
            continue
        lead = len(raw_line) - len(raw_line.lstrip())
        bullet = re.match(r"^([-*•]|\d+[.)])\s+", raw_line.lstrip())
        if bullet:
            lead += bullet.end()
        body = raw_line[lead:].rstrip("\n")
        offset = line_start + lead
        cursor = 0
        for end in _sentence_ends(body):
            chunk = body[cursor:end]
            trimmed = chunk.strip()
            if trimmed:
                s = offset + cursor + (len(chunk) - len(chunk.lstrip()))
                sentences.append(Sentence(len(sentences), s, s + len(trimmed), trimmed, topic))
            cursor = end
    return sentences


def find_span(text: str, quote: str) -> tuple[int, int] | None:
    """Locate ``quote`` in ``text`` ignoring whitespace differences and case. Returns offsets."""
    quote = normalize_space(quote).strip(" \"'“”")
    if not quote:
        return None
    idx = text.find(quote)
    if idx >= 0:
        return idx, idx + len(quote)
    parts = [re.escape(p) for p in quote.split(" ")]
    m = re.search(r"\s+".join(parts), text, flags=re.IGNORECASE)
    if m:
        return m.start(), m.end()
    return None
