# Recall

**Study questions that can prove their own answers.**

[![CI](https://github.com/IamSaketKukatkar/recall/actions/workflows/ci.yml/badge.svg)](https://github.com/IamSaketKukatkar/recall/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3d4759)
![License: MIT](https://img.shields.io/badge/license-MIT-3d4759)

Recall turns a student's notes or a textbook chapter (PDF, DOCX, Markdown or plain text) into practice questions: multiple choice, fill-in-the-blank, short answer and true/false. Every question is tied to the exact sentence in the source that proves its answer, and a rule-based verifier drops any question that the sentence does not support, showing the student why. Verified questions go into a spaced-repetition queue (SM-2, stored in SQLite) with weak-topic tracking, a progress view and Anki export.

Everything runs offline with no model downloads. An optional LLM can write more natural questions, but they have to pass the same verifier.

| Light | Dark |
| --- | --- |
| ![Answered question, light theme](docs/study-light.png) | ![Answered question, dark theme](docs/study-dark.png) |
| ![Source drawer with the cited sentence highlighted, light theme](docs/source-light.png) | ![Source drawer, dark theme](docs/source-dark.png) |
| ![Progress view, light theme](docs/progress-light.png) | ![Progress view, dark theme](docs/progress-dark.png) |
| ![Candidates rejected by the verifier, light theme](docs/rejected-light.png) | ![Rejected candidates, dark theme](docs/rejected-dark.png) |

The progress screenshots come from `--demo` mode, whose study history is produced by a simulated learner and labelled as such in the UI.

## The problem

Question generators, rule-based or model-based, fail quietly. A fill-in-the-blank picks the wrong span, a multiple-choice question offers two correct options, a true/false statement is labelled the wrong way round, or a model "remembers" a fact the notes never stated. A student has no way to tell, and practising a wrong fact is worse than not practising at all.

Recall treats every question as a claim that must be checked against its evidence before a student sees it:

- The question **cites one sentence** of the source by character offsets.
- A **verifier** checks the claim against that sentence (and, for wrong options, against the whole document).
- Anything that fails is **dropped with a reason** a person can check by hand, for example *"The answer's number 448 is not in the source"* or *"“starch” is also supported by: Plants use G3P to make glucose, sucrose and starch."*
- While studying, the student can **open the source drawer** to see the cited sentence highlighted in the original text.

## Features

- **Four question types:** multiple choice with same-type distractors from the document, fill-in-the-blank on key terms and numbers, short answer from definition patterns, and true/false (verbatim, or with one fact swapped).
- **Offline generation:** TF-IDF key-sentence selection spread across topics, term extraction (dates, years, numbers with units, ordinals, acronyms, proper nouns, recurring technical terms), and distractors drawn from the same term type elsewhere in the notes or, for numbers, plausible perturbations.
- **Optional LLM** through any OpenAI-compatible endpoint (`RECALL_LLM_BASE_URL`, `RECALL_LLM_API_KEY`, `RECALL_LLM_MODEL`). Its questions must quote their source sentence, which is located in the document; a quote that cannot be found fails the citation check.
- **Verifier with six checks** (below), every one reported per question in the UI and the API.
- **Spaced repetition:** SM-2 in SQLite, with due and new queues, interval previews on the grade buttons, streaks, accuracy, a 14-day activity chart, weak topics (by Markdown heading) and an all-topics table.
- **Anki export:** CSV with Anki's header directives (`#separator`, `#html`, `#tags column`, `#deck`), so it imports as Front / Back / Tags with no mapping. The back of each card includes the source sentence.
- **Study UI:** a centred single-column flow with a large question card, progress ring and streak, keyboard control (`1`-`4` to answer or grade, `Space` to flip or continue, `S` for source, `Esc` to close), light, dark and system themes, empty, loading and error states, and no build step.
- **Evaluation:** a hand-labelled set of good and bad questions and `python -m recall evaluate` for verifier precision, recall, per-defect catch rates and an ablation.

## How the verifier works

All checks are rule-based and deterministic. A question is accepted only if every check passes.

| Check | What it tests | Example rejection |
| --- | --- | --- |
| **Well formed** | Right shape for the type: one blank for fill-in, 4+ distinct options containing the key exactly once, answer of at most 8 words, True/False key. | *Multiple choice needs at least 4 options* |
| **Citation** | The cited text occurs in the document (offsets are re-anchored if they drifted) and is no longer than 600 characters. | *The cited text does not appear in the document* |
| **Answer entailed** | The answer's content words (after light stemming) and numbers occur in the cited sentence; the question restates that sentence (content-word coverage of 80% for blank prompts, 50% for natural questions); numbers and negation agree; for blanks, the answer sits in the same slot of the sentence. True statements need 90% coverage; False statements must be about the sentence (50%+) and contradicted by it, and not supported by any other sentence. | *The question flips the negation in the source sentence* |
| **Distractors not supported** | Each wrong option, put in place of the answer, must not be supported by any sentence in the document. | *“Sugarcane” is also supported by: “Maize and sugarcane are C4 plants.”* |
| **Not trivial** | The answer cannot be read off the question, the correct option does not stand out by length (twice the longest distractor), and it is not the only option that echoes the question's words. | *The answer can be read from the question wording* |
| **Not a duplicate** | Not the same fact (same cited sentence and answer) or a near-duplicate (content-word Jaccard of 0.8 or more) of a question already accepted. | *Near-duplicate of an earlier question* |

The thresholds live in `recall.verifier.Thresholds`, and every number below uses the defaults.

## Evaluation

`recall/data/labelled.jsonl` holds 76 questions over the three bundled chapters, written and labelled by hand for this project: 38 good and 38 bad, covering all four types (22 multiple choice, 21 true/false, 17 short answer, 16 fill-in-the-blank). The bad ones are the failure modes listed in the table below, including some deliberately hard cases (a pronoun in the source, a swapped Lok Sabha / Rajya Sabha age where every word is in the sentence) that a lexical verifier should not be expected to get right. The positive class is "good question", and the verifier predicts "good" when it accepts.

```bash
python -m recall evaluate --ablation
```

| Metric | Value |
| --- | --- |
| Precision (accepted questions that are good) | **0.875** (35 of 40) |
| Recall (good questions that are accepted) | **0.921** (35 of 38) |
| F1 | 0.897 |
| Bad questions rejected | 0.868 (33 of 38) |

Bad questions caught, by defect:

| Defect | Caught | Defect | Caught |
| --- | --- | --- | --- |
| Wrong answer (not in the cited sentence) | 4 / 4 | Answer leaked in the question | 4 / 4 |
| Wrong number | 4 / 4 | Duplicate | 4 / 4 |
| True/false labelled the wrong way | 5 / 5 | Correct option given away by length | 2 / 2 |
| Wrong sentence cited | 2 / 2 | Fabricated citation | 2 / 2 |
| Negation flipped | 2 / 3 | Another option is also correct | 2 / 4 |
| Roles swapped (every word present) | 2 / 4 | | |

Ablation, switching off one check at a time:

| Check disabled | Precision | Recall | Bad rejected |
| --- | --- | --- | --- |
| none | 0.875 | 0.921 | 0.868 |
| answer entailed | 0.649 | 0.974 | 0.474 |
| not a duplicate | 0.795 | 0.921 | 0.763 |
| not trivial | 0.814 | 0.921 | 0.789 |
| distractors not supported | 0.837 | 0.947 | 0.816 |
| well formed | 0.875 | 0.921 | 0.868 |
| citation | 0.875 | 0.921 | 0.868 |

Disabling the citation or well-formed check changes nothing on this set because answer entailment also fails every item without a usable citation, and the malformed items also fail another check.

**What it gets wrong.** The three good questions it rejects: a true statement whose source says "It" instead of "chlorophyll", a true statement that uses the full name "Directive Principles of State Policy" where the sentence uses the short form, and a multiple-choice item whose distractor ("mean squared error") appears in the same sentence for a different role. The five bad questions it accepts: two "roles swapped" items where every word is in the sentence, two items where a second option is also correct but phrased differently from the source ("rectified linear unit" for ReLU, "secular" asked through a paraphrased question), and a natural question that drops the source's "cannot".

**How the numbers were produced.** The labels were written before the verifier was measured against them and have not been changed since. Running the set once exposed one inconsistency: "supported elsewhere" for a False statement used a looser bar (85%) than a True statement (90%), which rejected a correctly labelled False item. That threshold was aligned with the True bar; no other change was made after measuring. The same person wrote the verifier and the labels, so treat these as a sanity check on a small set, not a benchmark.

### Offline generation on the bundled chapters

The same command also runs the offline generator on each sample, asking for 16 questions of all four types (seed 0):

| Sample | Words | Candidates checked | Accepted | Rejected | Main rejection reason |
| --- | --- | --- | --- | --- | --- |
| Indian Constitution | 509 | 29 | 16 | 13 | duplicate (13) |
| Neural networks | 567 | 27 | 16 | 11 | duplicate (9) |
| Photosynthesis | 505 | 28 | 16 | 12 | duplicate (11) |

The generator deliberately offers a second answer term per sentence, so most rejections are the duplicate check removing a second question about the same sentence. These counts say how many questions passed the verifier, not how many are good: the accepted generated questions have not been hand-labelled.

## Architecture

```mermaid
flowchart LR
    subgraph Input
        F[Notes or chapter<br/>PDF, DOCX, MD, TXT]
    end
    subgraph Generate
        S[Split sentences<br/>with offsets and topics]
        K[TF-IDF key sentences<br/>and answer terms]
        R[Rule-based builders<br/>cloze, MCQ, T/F, short]
        L[Optional LLM<br/>OpenAI-compatible]
    end
    V{Verifier<br/>6 checks}
    F --> S --> K --> R --> V
    S --> L --> V
    V -- accepted --> DB[(SQLite<br/>decks, cards, reviews)]
    V -- rejected with reasons --> DB
    DB --> Q[SM-2 queue]
    Q --> UI[Study UI]
    DB --> P[Progress and weak topics]
    DB --> A[Anki CSV]
    UI -- grades --> DB
```

| Module | Responsibility |
| --- | --- |
| `recall/text.py` | Sentence splitting with character offsets and Markdown topics, tokens, light stemming, numbers, negation. |
| `recall/generator.py` | TF-IDF sentence scoring, term extraction, distractors, the four question builders. |
| `recall/verifier.py` | The six checks and the thresholds. |
| `recall/llm.py` | Standard-library client for an OpenAI-compatible `/chat/completions` endpoint and quote anchoring. |
| `recall/pipeline.py` | Candidate streams, verification, per-type quotas. |
| `recall/scheduler.py`, `store.py` | SM-2 and the SQLite store (decks, questions, rejected candidates, cards, reviews, progress). |
| `recall/export.py` | Anki-compatible CSV. |
| `recall/evaluate.py` | Labelled-set metrics, ablation, generation statistics. |
| `recall/demo.py` | Demo decks and the simulated study history. |
| `recall/server.py`, `recall/static/` | FastAPI JSON API and a dependency-free single-page UI. |

## Quick start

```bash
git clone https://github.com/IamSaketKukatkar/recall.git
cd recall
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m recall serve --port 8110 --demo   # http://127.0.0.1:8110
```

`--demo` starts from a fresh demo database with the three sample chapters and a simulated nine-day study history. Without it, Recall opens empty and keeps your decks in `./.recall/recall.db`. Windows instructions, the optional LLM and troubleshooting are in **[SETUP.md](SETUP.md)**.

### CLI

```bash
python -m recall serve --port 8110 [--demo]
python -m recall generate notes.pdf                     # print verified questions with citations
python -m recall generate notes.docx -n 20 --types mcq,cloze --show-rejected
python -m recall generate sample:photosynthesis --json
python -m recall generate notes.md --save               # add as a deck to study in the UI
python -m recall evaluate [--ablation] [--json]
```

## Design decisions

- **Verification is rule-based, not model-judged.** Each rejection points at words, numbers or positions in one sentence, so it can be checked by hand, and the verifier behaves the same for rule-based and LLM questions.
- **One sentence per citation.** It keeps the evidence small enough to show in a drawer and to check lexically. Facts that need two sentences are out of scope (see limitations).
- **Prefer dropping to guessing.** The generator over-produces candidates and the verifier filters. When the notes cannot support more questions, Recall returns fewer rather than lowering the bar.
- **Distractors are checked against the whole document.** A wrong option that another sentence makes true is the most common way a multiple-choice question becomes unfair.
- **SM-2, unmodified.** It is simple, well documented and predictable. A failed recall resets repetitions and leaves the ease factor alone; the grade buttons show the interval each choice will give.
- **No frontend build step.** Plain HTML, CSS and JavaScript, system fonts, a strict Content Security Policy (the inline theme script is allowed by hash), and one set of CSS custom properties for both themes.

## Limitations

- The verifier is lexical. It cannot detect a swapped relationship when every word of the claim is in the sentence ("Rajya Sabha ... 25 years"), and it rejects true statements that rely on pronouns or paraphrase. Both show up in the evaluation above.
- A distractor that is correct but worded differently from the source (a synonym, an expansion of an acronym) is not caught.
- The labelled set is small (76 items, three short chapters) and was written by the author of the verifier.
- Rule-based question quality depends on the writing style of the notes. Short answers only come from definition patterns ("X is a ...", "... is called X"), so some documents get none; the Indian Constitution sample gets none at 16 questions. Distractors for common words can be implausible.
- Sentences that start with a pronoun ("It reflects green light") are skipped by the generator because they cannot be understood alone.
- English only. Scanned PDFs need OCR first.
- The LLM path is covered by tests with a mocked endpoint; its question quality was not measured.
- Demo progress data is simulated and labelled as such; it says nothing about real learning outcomes.

## License

MIT, see [LICENSE](LICENSE).
