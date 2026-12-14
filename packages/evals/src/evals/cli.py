"""Eval CLI: validate gold data, record responses, and score a replay.

Fail-closed by design: any golden defect or replay gap prints every error to
stderr and exits 1. ``run`` never calls live models — it replays recorded
outcomes. Use ``record`` to capture results from a running API on demand.
"""

import argparse
import asyncio
import random
import subprocess
import sys
from collections import Counter
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

from pydantic import ValidationError

from common.config import get_settings
from evals.corpus import fetch_corpus_accessions
from evals.golden import GoldenItem, GoldenValidationError, verify_accessions_in_corpus
from evals.loader import load_golden
from evals.recording import record_answers
from evals.runner import ReplayAnswerer, ReplayError, render_report, run_golden


def _git_sha() -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return proc.stdout.strip()


def _cmd_validate(args: argparse.Namespace) -> int:
    items = load_golden(Path(args.golden))
    if args.check_corpus:
        try:
            settings = get_settings()
        except ValidationError:
            raise GoldenValidationError(
                [
                    "--check-corpus needs DATABASE_URL set "
                    "(run `make dev`; see .env.example)"
                ]
            ) from None
        accessions = asyncio.run(fetch_corpus_accessions(settings.database_url))
        verify_accessions_in_corpus(items, accessions)
    counts = Counter(item.answer_type for item in items)
    print(
        f"OK: n={len(items)} (numeric={counts['numeric']} "
        f"comparative={counts['comparative']} "
        f"unanswerable={counts['unanswerable']})"
    )
    # Per-item loosening must be visible in review, never silent (eval-auditor).
    nonzero = [
        f"{item.id}={item.tolerance}" for item in items if Decimal(item.tolerance) != 0
    ]
    if nonzero:
        print("non-zero tolerances: " + " ".join(nonzero))
    return 0


def _selected_items(args: argparse.Namespace) -> tuple[GoldenItem, ...]:
    items = load_golden(Path(args.golden))
    if args.subset is None:
        return items
    if not 1 <= args.subset <= len(items):
        raise ReplayError(
            f"cannot select {args.subset} items from {len(items)} references"
        )
    indices = sorted(random.Random(args.seed).sample(range(len(items)), args.subset))
    return tuple(items[index] for index in indices)


def _cmd_run(args: argparse.Namespace) -> int:
    items = _selected_items(args)
    answerer = ReplayAnswerer.from_jsonl(Path(args.replay))
    run = asyncio.run(
        run_golden(
            items,
            answerer,
            mode="replay",
            git_sha=args.git_sha or _git_sha(),
            model_ids=answerer.model_ids,
            prompt_hashes=answerer.prompt_hashes,
        )
    )
    print(render_report(run, items), end="")
    if args.out:
        Path(args.out).write_text(
            "".join(result.model_dump_json() + "\n" for result in run.results),
            encoding="utf-8",
        )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evals")
    sub = parser.add_subparsers(dest="command", required=True)

    validate = sub.add_parser(
        "validate", help="fail-closed validation of a golden JSONL file"
    )
    validate.add_argument("golden", help="path to the golden JSONL file")
    validate.add_argument(
        "--check-corpus",
        action="store_true",
        help="also verify every cited accession is a filing in the corpus "
        "(read-only SELECT; needs DATABASE_URL)",
    )

    run = sub.add_parser(
        "run", help="run the golden set against a recorded replay (offline)"
    )
    run.add_argument("--golden", required=True, help="path to the golden JSONL file")
    run.add_argument(
        "--replay", required=True, help="path to the recorded outcomes JSONL"
    )
    run.add_argument("--out", help="write per-item results JSONL here")
    run.add_argument("--git-sha", help="override the git SHA recorded in the report")

    record = sub.add_parser("record", help="record responses from a running /ask API")
    record.add_argument("--golden", required=True, help="path to the golden JSONL file")
    record.add_argument("--out", required=True, help="new replay JSONL file")
    record.add_argument("--api-url", default="http://localhost:8000/ask")

    for command in (run, record):
        command.add_argument(
            "--subset", type=int, help="number of reference items to select"
        )
        command.add_argument(
            "--seed", type=int, default=0, help="seed for subset selection"
        )

    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            return _cmd_validate(args)
        if args.command == "record":
            items = _selected_items(args)
            record_answers(items, args.api_url, Path(args.out))
            print(f"Recorded n={len(items)} to {args.out}")
            return 0
        return _cmd_run(args)
    except (GoldenValidationError, ReplayError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
