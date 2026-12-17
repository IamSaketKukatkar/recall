"""Command line interface: serve, generate, evaluate."""

from __future__ import annotations

import argparse
import json
import sys
import textwrap
from pathlib import Path

from . import __version__
from .documents import DocumentError, load_path, sample
from .models import BLANK, QUESTION_TYPES, TYPE_LABELS


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    factory = "recall.server:demo_app" if args.demo else "recall.server:default_app"
    if args.demo:
        print("Demo mode: bundled sample decks with a simulated study history.", file=sys.stderr)
    uvicorn.run(factory, factory=True, host=args.host, port=args.port, log_level="info")
    return 0


def _read_input(path: str) -> tuple[str, str]:
    if path.startswith("sample:"):
        s = sample(path.split(":", 1)[1])
        return s.text, s.title
    if path == "-":
        return sys.stdin.read(), "stdin"
    return load_path(path), Path(path).name


def cmd_generate(args: argparse.Namespace) -> int:
    from .pipeline import build_questions

    try:
        text, name = _read_input(args.path)
    except DocumentError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    types = tuple(t.strip() for t in args.types.split(",") if t.strip() in QUESTION_TYPES)
    if not types:
        print(f"error: --types must name some of {', '.join(QUESTION_TYPES)}", file=sys.stderr)
        return 2
    res = build_questions(text, count=args.count, types=types, use_llm=args.llm, seed=args.seed)
    if args.llm and res.llm_error:
        print(f"warning: optional LLM failed, used rules only ({res.llm_error})", file=sys.stderr)

    if args.save:
        from .server import home
        from .store import Store

        store = Store(home() / "recall.db")
        deck_id = store.add_deck(
            name,
            text,
            res.accepted,
            res.rejected,
            verdicts=dict(enumerate(res.verdicts)),
            source_name=name,
            stats=res.stats(),
        )
        print(f"saved deck {deck_id} to {home() / 'recall.db'}", file=sys.stderr)

    if args.json:
        out = {
            "source": name,
            "stats": res.stats(),
            "accepted": [q.to_dict() for q in res.accepted],
            "rejected": [{**q.to_dict(), "reasons": v.reasons} for q, v in res.rejected],
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0

    wrap = textwrap.TextWrapper(width=96, initial_indent="     ", subsequent_indent="     ")
    st = res.stats()
    print(f"{name}: {st['accepted']} questions passed the verifier, {st['rejected']} rejected\n")
    for i, q in enumerate(res.accepted, 1):
        print(f"{i:>3}. [{TYPE_LABELS[q.type]}] {q.prompt}")
        if q.type == "mcq":
            for letter, opt in zip("ABCD", q.options, strict=False):
                print(f"       {letter}. {opt}")
        print(f"     answer: {q.answer}")
        print(wrap.fill(f"source ({q.topic}): {q.source_text}"))
        print()
    if args.show_rejected and res.rejected:
        print("Rejected by the verifier:\n")
        for q, v in res.rejected:
            print(f"  x [{TYPE_LABELS.get(q.type, q.type)}] {q.prompt.replace(BLANK, '___')}")
            print(f"    answer: {q.answer}")
            for r in v.reasons:
                print(f"    - {r}")
            print()
    return 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    from .evaluate import ablation, evaluate, format_report, generation_stats, load_labelled

    items = load_labelled(args.labelled) if args.labelled else load_labelled()
    result = evaluate(items)
    gen = generation_stats() if not args.no_generation else None
    abl = ablation(items) if args.ablation else None
    if args.json:
        print(json.dumps({"verifier": result, "ablation": abl, "generation": gen}, indent=2))
    else:
        print(format_report(result, gen, abl))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="recall",
        description="Source-grounded study questions with a verifier and spaced repetition.",
    )
    p.add_argument("--version", action="version", version=f"recall {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("serve", help="start the web UI")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8110)
    s.add_argument(
        "--demo",
        action="store_true",
        help="fresh demo database with the sample decks and a simulated history",
    )
    s.set_defaults(func=cmd_serve)

    g = sub.add_parser("generate", help="generate verified questions from a file")
    g.add_argument(
        "path",
        help="PDF, DOCX, Markdown or text file; '-' for stdin; "
        "or sample:<slug> (photosynthesis, indian-constitution, "
        "neural-networks)",
    )
    g.add_argument("-n", "--count", type=int, default=12)
    g.add_argument(
        "--types", default=",".join(QUESTION_TYPES), help="comma-separated: mcq,cloze,short,tf"
    )
    g.add_argument("--llm", action="store_true", help="also ask the optional LLM for questions")
    g.add_argument("--seed", type=int, default=0)
    g.add_argument("--json", action="store_true")
    g.add_argument("--show-rejected", action="store_true")
    g.add_argument("--save", action="store_true", help="save as a deck in the study database")
    g.set_defaults(func=cmd_generate)

    e = sub.add_parser("evaluate", help="measure verifier precision and recall")
    e.add_argument("--labelled", help="path to a labelled JSONL file (default: bundled set)")
    e.add_argument("--ablation", action="store_true", help="also switch off each check in turn")
    e.add_argument(
        "--no-generation", action="store_true", help="skip the generation statistics on the samples"
    )
    e.add_argument("--json", action="store_true")
    e.set_defaults(func=cmd_evaluate)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)
