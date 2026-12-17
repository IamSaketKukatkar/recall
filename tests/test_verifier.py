import pytest

from recall.models import BLANK, Question
from recall.text import find_span
from recall.verifier import CHECK_NAMES, Thresholds, Verifier, coverage, statement_of


def q_from(doc, qtype, prompt, answer, source, options=None):
    span = find_span(doc, source) or (-1, -1)
    return Question(qtype, prompt, answer, span[0], span[1], source, options=options or [])


def failed(doc, q):
    return Verifier(doc).verify(q).failed


def test_good_cloze_passes(photo):
    q = q_from(
        photo,
        "cloze",
        f"Light energy splits water molecules in a step called {BLANK}.",
        "photolysis",
        "Light energy splits water molecules in a step called photolysis.",
    )
    v = Verifier(photo).verify(q)
    assert v.accepted, v.reasons
    assert [c.name for c in v.checks] == list(CHECK_NAMES)


def test_fabricated_citation_rejected(photo):
    q = q_from(
        photo,
        "cloze",
        f"Chloroplasts contain their own {BLANK}.",
        "DNA",
        "Chloroplasts contain their own DNA and ribosomes.",
    )
    assert "citation" in failed(photo, q)


def test_drifted_offsets_are_reanchored(photo):
    src = "Light energy splits water molecules in a step called photolysis."
    q = Question("cloze", src.replace("photolysis", BLANK), "photolysis", 0, 5, src)
    v = Verifier(photo).verify(q)
    assert v.accepted
    assert photo[q.source_start : q.source_end] == src


def test_answer_not_in_span(photo):
    q = q_from(
        photo,
        "short",
        "Where does the Calvin cycle take place?",
        "thylakoid membranes",
        "The Calvin cycle takes place in the stroma and does not need light directly.",
    )
    v = Verifier(photo).verify(q)
    assert v.failed == ["answer_entailed"]
    assert "not in the cited sentence" in v.reasons[0]


def test_wrong_number_in_answer(constitution):
    q = q_from(
        constitution,
        "cloze",
        f"At its commencement, the Constitution contained {BLANK} articles.",
        "448",
        "At its commencement, the Constitution contained 395 articles arranged in 22 parts "
        "and 8 schedules.",
    )
    assert "answer_entailed" in failed(constitution, q)


def test_slot_mismatch_detected(photo):
    # Every word is in the source, but "red" is not the word that follows "and".
    q = q_from(
        photo,
        "cloze",
        f"Chlorophyll absorbs mostly blue and {BLANK} light.",
        "red",
        "Chlorophyll absorbs mostly red and blue light.",
    )
    v = Verifier(photo).verify(q)
    assert v.failed == ["answer_entailed"]
    assert "position" in v.reasons[0]


def test_tf_true_with_wrong_number(nn):
    q = q_from(
        nn,
        "tf",
        "The tanh function maps inputs to the range from 0 to 1.",
        "True",
        "The tanh function maps inputs to the range from -1 to 1.",
    )
    assert "answer_entailed" in failed(nn, q)


def test_tf_polarity_flip(photo):
    q = q_from(
        photo,
        "tf",
        "The Calvin cycle needs light directly.",
        "True",
        "The Calvin cycle takes place in the stroma and does not need light directly.",
    )
    v = Verifier(photo).verify(q)
    assert "negation" in v.reasons[0]


def test_tf_false_that_is_true(photo):
    s = "Most enzymes in temperate plants work best at around 25 degrees Celsius."
    q = q_from(photo, "tf", s, "False", s)
    assert "supported" in Verifier(photo).verify(q).reasons[0]


def test_tf_false_good(constitution):
    q = q_from(
        constitution,
        "tf",
        "The words socialist and secular were added by the 44th Amendment.",
        "False",
        "The words socialist and secular were added by the 42nd Amendment in 1976.",
    )
    assert Verifier(constitution).verify(q).accepted


def test_tf_false_off_topic(constitution):
    q = q_from(
        constitution,
        "tf",
        "Judges retire at 70 in most high courts of Europe.",
        "False",
        "Article 17 abolishes untouchability.",
    )
    assert "not about" in Verifier(constitution).verify(q).reasons[0]


def test_supported_distractor(photo):
    q = q_from(
        photo,
        "mcq",
        f"Plants use G3P to make {BLANK}.",
        "glucose",
        "Plants use G3P to make glucose, sucrose and starch.",
        ["glucose", "starch", "oxygen", "chlorophyll"],
    )
    v = Verifier(photo).verify(q)
    assert v.failed == ["distractors_unsupported"]
    assert "starch" in v.reasons[0]


def test_distractor_same_as_answer(nn):
    q = q_from(
        nn,
        "mcq",
        f"The size of that step is set by the {BLANK}.",
        "learning rate",
        "The size of that step is set by the learning rate.",
        ["learning rate", "the learning rates", "momentum", "batch size"],
    )
    v = Verifier(nn).verify(q)
    assert v.failed == ["distractors_unsupported"]
    assert "same as the answer" in v.reasons[0]


def test_mcq_needs_four_options(nn):
    q = q_from(
        nn,
        "mcq",
        f"The size of that step is set by the {BLANK}.",
        "learning rate",
        "The size of that step is set by the learning rate.",
        ["learning rate", "momentum"],
    )
    assert "well_formed" in failed(nn, q)


def test_answer_leak(constitution):
    q = q_from(
        constitution,
        "short",
        "Which article, Article 17, abolishes untouchability?",
        "Article 17",
        "Article 17 abolishes untouchability.",
    )
    assert failed(constitution, q) == ["not_trivial"]


def test_length_tell(constitution):
    ans = "Justice, liberty, equality and fraternity"
    q = q_from(
        constitution,
        "mcq",
        "What does the Preamble promise to all citizens?",
        ans,
        "The Preamble promises justice, liberty, equality and fraternity to all citizens.",
        [ans, "Housing", "Jobs", "Land"],
    )
    assert "not_trivial" in failed(constitution, q)


def test_duplicates_removed(nn):
    v = Verifier(nn)
    src = "The size of that step is set by the learning rate."
    a = q_from(nn, "cloze", f"The size of that step is set by the {BLANK}.", "learning rate", src)
    b = q_from(nn, "cloze", f"The size of that step is set by the {BLANK}.", "learning rate", src)
    assert v.verify(a).accepted
    vb = v.verify(b)
    assert vb.failed == ["not_duplicate"]


def test_record_false_does_not_remember(nn):
    v = Verifier(nn)
    src = "The size of that step is set by the learning rate."
    a = q_from(nn, "cloze", f"The size of that step is set by the {BLANK}.", "learning rate", src)
    assert v.verify(a, record=False).accepted
    assert v.verify(a).accepted
    v.reset()
    assert v.verify(a).accepted


def test_disabled_checks_are_skipped(constitution):
    q = q_from(
        constitution,
        "short",
        "Which article, Article 17, abolishes untouchability?",
        "Article 17",
        "Article 17 abolishes untouchability.",
    )
    v = Verifier(constitution, disabled={"not_trivial"}).verify(q)
    assert v.accepted
    assert "Skipped" in next(c.detail for c in v.checks if c.name == "not_trivial")


@pytest.mark.parametrize(
    ("prompt", "answer", "problem"),
    [
        ("Hi", "x", "too short"),
        (f"Two {BLANK} blanks {BLANK} here", "x", "exactly one blank"),
        (f"A fine prompt with a {BLANK}", "", "empty"),
    ],
)
def test_well_formed_problems(nn, prompt, answer, problem):
    q = Question("cloze", prompt, answer, -1, -1, "nope")
    v = Verifier(nn).verify(q)
    assert problem in v.checks[0].detail.lower()


def test_tf_answer_must_be_true_or_false(nn):
    q = Question("tf", "The sigmoid function squashes inputs.", "Yes", -1, -1, "")
    assert "true or false" in Verifier(nn).verify(q).checks[0].detail.lower()


def test_statement_and_coverage_helpers():
    q = Question("cloze", f"The sky is {BLANK}.", "blue", 0, 1, "x")
    assert statement_of(q) == "The sky is blue."
    assert statement_of(q, "green") == "The sky is green."
    assert statement_of(Question("short", "What colour is the sky?", "blue", 0, 1, "x")).endswith(
        "blue"
    )
    cov, missing = coverage("The sky is green", "The sky is blue")
    assert cov == 0.5 and missing == ["green"]


def test_thresholds_are_configurable(nn):
    q = q_from(
        nn,
        "tf",
        "Pooling layers shrink the size of maps in every network.",
        "True",
        "Pooling layers shrink the size of feature maps and make the network less sensitive "
        "to small shifts.",
    )
    assert not Verifier(nn).verify(q).accepted
    assert Verifier(nn, Thresholds(tf_coverage=0.5)).verify(q).accepted
