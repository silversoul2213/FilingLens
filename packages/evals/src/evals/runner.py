"""Deterministic eval runner over the golden set.

The runner consumes answers through the ``Answerer`` protocol — the real
``/ask`` service lands on main and slots in behind the same seam; tests and
offline runs use ``ReplayAnswerer`` over recorded outcomes. Replay mode is
deterministic by construction: no randomness, no clocks, stable item ordering,
and a fail-closed replay file (missing or duplicate recordings raise instead
of silently degrading). Reports carry the provenance the eval rules require —
exact n per slice, mode, git SHA, model ids, prompt hashes — and say outright
that no metrics are computed yet (Phase 3 metric functions land separately).
"""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, ValidationError

from evals.golden import AnswerType, GoldenItem

Mode = Literal["replay", "live"]
_SLICES: tuple[AnswerType, ...] = ("numeric", "comparative", "unanswerable")


class ReplayError(Exception):
    """The replay recording is missing, malformed, or incomplete."""


class Citation(BaseModel):
    """One resolved ``[accession:section]`` citation from an answer."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    accession: str
    section_key: str


class AskOutcome(BaseModel):
    """What the answerer returned for one question."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    abstained: bool
    answer_text: str | None
    citations: tuple[Citation, ...]


class Answerer(Protocol):
    """The seam to the ``/ask`` service (or a recording of it)."""

    async def ask(self, question: str) -> AskOutcome: ...


class ItemResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    item_id: str
    answer_type: AnswerType
    outcome: AskOutcome


class EvalRun(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    mode: Mode
    git_sha: str
    model_ids: tuple[str, ...]
    prompt_hashes: tuple[str, ...]
    results: tuple[ItemResult, ...]


class _ReplayMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["meta"]
    model_ids: tuple[str, ...]
    prompt_hashes: tuple[str, ...]


class _ReplayRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["outcome"]
    question: str
    abstained: bool
    answer_text: str | None
    citations: tuple[Citation, ...]


class ReplayAnswerer:
    """Answers from a recorded JSONL file; fails closed on any gap.

    File format: line 1 is the meta record (``kind: meta`` with the recording's
    model ids and prompt hashes); every further line is one recorded outcome
    keyed by exact question text.
    """

    def __init__(self, meta: _ReplayMeta, outcomes: dict[str, AskOutcome]) -> None:
        self._meta = meta
        self._outcomes = outcomes

    @property
    def model_ids(self) -> tuple[str, ...]:
        return self._meta.model_ids

    @property
    def prompt_hashes(self) -> tuple[str, ...]:
        return self._meta.prompt_hashes

    @classmethod
    def from_jsonl(cls, path: Path) -> "ReplayAnswerer":
        if not path.is_file():
            raise ReplayError(f"no such file: {path}")
        lines = [
            (lineno, raw)
            for lineno, raw in enumerate(
                path.read_text(encoding="utf-8").splitlines(), 1
            )
            if raw.strip()
        ]
        if not lines:
            raise ReplayError(f"replay file is empty: {path}")
        first_lineno, first_raw = lines[0]
        try:
            meta = _ReplayMeta.model_validate(json.loads(first_raw))
        except (json.JSONDecodeError, ValidationError) as exc:
            raise ReplayError(
                f"line {first_lineno}: first line must be the meta record "
                f"({{'kind': 'meta', ...}}) — {exc}"
            ) from None
        outcomes: dict[str, AskOutcome] = {}
        for lineno, raw in lines[1:]:
            try:
                record = _ReplayRecord.model_validate(json.loads(raw))
            except (json.JSONDecodeError, ValidationError) as exc:
                raise ReplayError(
                    f"line {lineno}: bad outcome record — {exc}"
                ) from None
            if record.question in outcomes:
                raise ReplayError(
                    f"line {lineno}: duplicate question in replay: {record.question!r}"
                )
            outcomes[record.question] = AskOutcome(
                abstained=record.abstained,
                answer_text=record.answer_text,
                citations=record.citations,
            )
        return cls(meta, outcomes)

    async def ask(self, question: str) -> AskOutcome:
        try:
            return self._outcomes[question]
        except KeyError:
            raise ReplayError(
                f"question not recorded in replay: {question!r}"
            ) from None


async def run_golden(
    items: Sequence[GoldenItem],
    answerer: Answerer,
    *,
    mode: Mode,
    git_sha: str,
    model_ids: Sequence[str],
    prompt_hashes: Sequence[str],
) -> EvalRun:
    """Ask every golden question in file order and record the raw outcomes."""
    results = [
        ItemResult(
            item_id=item.id,
            answer_type=item.answer_type,
            outcome=await answerer.ask(item.question),
        )
        for item in items
    ]
    return EvalRun(
        mode=mode,
        git_sha=git_sha,
        model_ids=tuple(model_ids),
        prompt_hashes=tuple(prompt_hashes),
        results=tuple(results),
    )


def render_report(run: EvalRun) -> str:
    """Human-readable per-slice report; exact n everywhere, no percentages."""
    lines = [
        "FilingLens eval report",
        f"mode={run.mode}  git_sha={run.git_sha}",
        f"model_ids={','.join(run.model_ids) or '(none)'}  "
        f"prompt_hashes={','.join(run.prompt_hashes) or '(none)'}",
        f"n={len(run.results)} total",
    ]
    for slice_name in _SLICES:
        in_slice = [r for r in run.results if r.answer_type == slice_name]
        abstained = sum(1 for r in in_slice if r.outcome.abstained)
        lines.append(
            f"  {slice_name:<13} n={len(in_slice)}  "
            f"answered={len(in_slice) - abstained}  abstained={abstained}"
        )
    lines.append(
        "no metrics computed — Phase 3 metric functions land separately; "
        "this run records response shapes only"
    )
    return "\n".join(lines) + "\n"
