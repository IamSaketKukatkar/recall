from recall.generator import Generator, generate_candidates
from recall.models import BLANK, QUESTION_TYPES
from recall.pipeline import build_questions
from recall.verifier import Verifier


def test_key_sentences_skip_context_dependent(photo):
    g = Generator(photo)
    keys = g.key_sentences()
    assert keys
    assert not any(s.text.lower().startswith(("it ", "this ", "they ")) for s in keys)


def test_key_sentences_spread_topics(photo):
    g = Generator(photo)
    first = g.key_sentences()[:5]
    assert len({s.topic for s in first}) == 5


def test_terms_found(constitution):
    g = Generator(constitution)
    kinds = {t.kind for ts in g.terms for t in ts}
    assert {"date", "year", "number", "ordinal", "proper", "term"} <= kinds
    date_terms = [t.text for ts in g.terms for t in ts if t.kind == "date"]
    assert "26 January 1950" in date_terms


def test_number_distractors_perturbed(nn):
    g = Generator(nn)
    s = next(s for s in g.sentences if "mini-batch contains" in s.text)
    term = next(t for t in g.terms[s.index] if t.text == "32")
    ds = g.distractors(term, s)
    assert len(ds) >= 3 and "32" not in ds and all(d.isdigit() for d in ds)


def test_ordinal_and_date_perturbations(constitution):
    g = Generator(constitution)
    for kind in ("ordinal", "date", "year"):
        s, term = next((s, t) for s in g.sentences for t in g.terms[s.index] if t.kind == kind)
        ds = g.distractors(term, s)
        assert len(ds) >= 3 and term.text not in ds


def test_cloze_and_mcq_shapes(photo):
    g = Generator(photo)
    s = next(s for s in g.sentences if "step called photolysis" in s.text)
    term = next(t for t in g.terms[s.index] if t.text == "photolysis")
    c = g.cloze(s, term)
    assert c.prompt.count(BLANK) == 1 and c.answer == "photolysis"
    m = g.mcq(s, term, Verifier(photo))
    assert m is not None and len(m.options) == 4 and "photolysis" in m.options


def test_short_answer_patterns(photo, nn):
    g = Generator(photo)
    s = next(s for s in g.sentences if s.text.startswith("The fluid that fills"))
    q = g.short_answer(s)
    assert q.prompt == "What is the fluid that fills the space around the grana called?"
    assert q.answer == "stroma"
    g2 = Generator(nn)
    s2 = next(s for s in g2.sentences if s.text.startswith("Dropout is a"))
    q2 = g2.short_answer(s2)
    assert q2.answer == "Dropout" and q2.prompt.startswith("What is a regularisation method")


def test_true_false_both_kinds(constitution):
    cands = generate_candidates(constitution, types=("tf",))
    answers = {q.answer for q in cands}
    assert answers == {"True", "False"}


def test_deterministic(photo):
    a = [q.to_dict() for q in generate_candidates(photo)]
    b = [q.to_dict() for q in generate_candidates(photo)]
    assert a == b


def test_build_questions_all_verified(photo, constitution, nn):
    for doc in (photo, constitution, nn):
        res = build_questions(doc, count=16)
        assert len(res.accepted) == 16
        assert len(res.verdicts) == 16
        assert all(v.accepted for v in res.verdicts)
        assert all(not v.accepted for _, v in res.rejected)
        for q in res.accepted:
            assert doc[q.source_start : q.source_end] == q.source_text
        assert set(res.stats()["by_type"]) <= set(QUESTION_TYPES)


def test_build_respects_types(nn):
    res = build_questions(nn, count=6, types=("cloze",))
    assert {q.type for q in res.accepted} == {"cloze"}


def test_short_text_gives_few_questions():
    res = build_questions(
        "Water boils at 100 degrees Celsius at sea level on Earth today.", count=10
    )
    assert len(res.accepted) <= 2
