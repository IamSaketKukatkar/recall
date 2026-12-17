from recall.text import (
    content_stems,
    find_span,
    has_negation,
    jaccard,
    numbers,
    split_sentences,
    stem,
)


def test_split_tracks_offsets_and_topics(constitution):
    sents = split_sentences(constitution)
    assert len(sents) > 30
    for s in sents:
        assert constitution[s.start : s.end] == s.text
    assert sents[0].topic == "Making the Constitution"
    assert not any(s.text.startswith("#") for s in sents)


def test_split_keeps_initials_and_abbreviations():
    texts = [
        s.text
        for s in split_sentences(
            "Dr. B. R. Ambedkar chaired it. The cycle exports G3P. Plants use G3P."
        )
    ]
    assert texts == ["Dr. B. R. Ambedkar chaired it.", "The cycle exports G3P.", "Plants use G3P."]


def test_split_bullets_are_sentences():
    sents = split_sentences("## Topic\n\n- First point here.\n- Second point here.\n")
    assert [s.text for s in sents] == ["First point here.", "Second point here."]
    assert all(s.topic == "Topic" for s in sents)


def test_numbers_normalise():
    assert numbers("the 42nd Amendment in 1,976 added six and 0.5 and -1") == {
        "42",
        "1976",
        "6",
        "0.5",
        "-1",
    }
    assert numbers("half of them") == {"0.5"}


def test_stem_variants():
    assert stem("molecules") == stem("molecule")
    assert stem("reactions") == "reaction"
    assert stem("glass") == "glass"
    assert stem("six") == "6"


def test_content_stems_drop_stopwords():
    assert content_stems("The cell is in the leaf") == ["cell", "leaf"]


def test_negation():
    assert has_negation("It does not need light")
    assert has_negation("It cannot learn XOR")
    assert not has_negation("It needs light")


def test_find_span_ignores_whitespace_and_case():
    text = "Alpha beta.\nGamma   delta epsilon."
    assert find_span(text, "gamma delta epsilon.") == (12, len(text))
    assert find_span(text, "not here") is None
    assert find_span(text, "") is None


def test_jaccard():
    assert jaccard({"a"}, {"a"}) == 1.0
    assert jaccard({"a"}, {"b"}) == 0.0
    assert jaccard(set(), set()) == 1.0
