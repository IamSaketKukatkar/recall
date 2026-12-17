import json

from recall.cli import main
from recall.evaluate import ablation, evaluate, format_report, load_labelled


def test_labelled_set_is_balanced_and_valid():
    items = load_labelled()
    assert len(items) >= 70
    assert {i.label for i in items} == {"good", "bad"}
    assert all(i.defect for i in items if i.label == "bad")
    assert len({i.id for i in items}) == len(items)


def test_evaluate_metrics_consistent():
    r = evaluate()
    assert r["tp"] + r["fp"] + r["fn"] + r["tn"] == r["items"]
    assert r["precision"] == r["tp"] / (r["tp"] + r["fp"])
    assert r["recall"] == r["tp"] / (r["tp"] + r["fn"])
    # Floors, not exact values: they guard against regressions in the verifier.
    assert r["precision"] >= 0.8 and r["recall"] >= 0.85
    assert "precision" in format_report(r)


def test_evaluate_does_not_mutate_items():
    items = load_labelled()
    before = [i.question.to_dict() for i in items]
    evaluate(items)
    assert [i.question.to_dict() for i in items] == before


def test_ablation_shows_entailment_matters():
    rows = {a["disabled"]: a for a in ablation()}
    assert rows["answer_entailed"]["precision"] < rows["none"]["precision"]


def test_cli_evaluate_json(capsys):
    assert main(["evaluate", "--json", "--no-generation"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["verifier"]["items"] >= 70 and out["generation"] is None


def test_cli_evaluate_text(capsys):
    assert main(["evaluate", "--ablation"]) == 0
    out = capsys.readouterr().out
    assert "precision" in out and "ablation" in out and "Offline generation" in out


def test_cli_generate_sample(capsys):
    assert main(["generate", "sample:photosynthesis", "-n", "5", "--show-rejected"]) == 0
    out = capsys.readouterr().out
    assert "passed the verifier" in out and "source (" in out


def test_cli_generate_file_json_and_save(tmp_path, capsys, monkeypatch, nn):
    monkeypatch.setenv("RECALL_HOME", str(tmp_path / "home"))
    p = tmp_path / "notes.md"
    p.write_text(nn)
    assert main(["generate", str(p), "-n", "4", "--types", "cloze,mcq", "--json", "--save"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert len(out["accepted"]) == 4
    assert {q["type"] for q in out["accepted"]} <= {"cloze", "mcq"}
    assert (tmp_path / "home" / "recall.db").exists()


def test_cli_generate_errors(tmp_path, capsys):
    assert main(["generate", str(tmp_path / "missing.pdf")]) == 2
    assert main(["generate", "sample:photosynthesis", "--types", "essay"]) == 2
