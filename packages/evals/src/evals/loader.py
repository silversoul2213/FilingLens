"""Fail-closed JSONL loader/dumper for the golden set.

Loading validates every line and refuses the whole file on any problem,
reporting all offending lines at once (the human fixes them in one pass).
Dumping emits one JSON object per line in schema field order; accepted files
round-trip byte-stably because numbers live as strings end to end.
"""

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from evals.golden import GoldenItem, GoldenValidationError, validate_items


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """json.loads is last-wins on duplicate keys; a gold line must not be."""
    record: dict[str, Any] = {}
    for key, value in pairs:
        if key in record:
            raise ValueError(f"duplicate key {key!r} in JSON object")
        record[key] = value
    return record


def load_json_line(raw: str) -> object:
    value: object = json.loads(raw, object_pairs_hook=_no_duplicate_keys)
    return value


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
            record = load_json_line(raw)
        except ValueError as exc:  # JSONDecodeError is a ValueError subclass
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
    lines = []
    for item in items:
        data = item.model_dump()
        if "compare_accession" not in item.model_fields_set:
            data.pop("compare_accession")
        lines.append(json.dumps(data, ensure_ascii=False) + "\n")
    return "".join(lines)
