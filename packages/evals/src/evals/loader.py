"""Fail-closed JSONL loader/dumper for the golden set.

Loading validates every line and refuses the whole file on any problem,
reporting all offending lines at once (the human fixes them in one pass).
Dumping emits one JSON object per line in schema field order; accepted files
round-trip byte-stably because numbers live as strings end to end.
"""

import json
from collections.abc import Iterable
from pathlib import Path

from pydantic import ValidationError

from evals.golden import GoldenItem, GoldenValidationError, validate_items


def load_golden(path: Path) -> tuple[GoldenItem, ...]:
    """Load and validate a golden JSONL file, failing closed on any defect."""
    if not path.is_file():
        raise GoldenValidationError([f"no such file: {path}"])
    errors: list[str] = []
    items: list[GoldenItem] = []
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        try:
            record = json.loads(raw)
        except json.JSONDecodeError as exc:
            errors.append(f"line {lineno}: invalid JSON — {exc}")
            continue
        try:
            items.append(GoldenItem.model_validate(record))
        except ValidationError as exc:
            errors.append(f"line {lineno}: {exc}")
    if errors:
        raise GoldenValidationError(errors)
    validate_items(items)
    return tuple(items)


def dump_golden(items: Iterable[GoldenItem]) -> str:
    """Serialize items to JSONL, one object per line in schema field order."""
    return "".join(
        json.dumps(item.model_dump(), ensure_ascii=False) + "\n" for item in items
    )
