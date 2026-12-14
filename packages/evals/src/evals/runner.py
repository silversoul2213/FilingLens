"""Deterministic eval runner over the golden set.

The runner consumes answers through the ``Answerer`` protocol — the real
``/ask`` service lands on main and slots in behind the same seam; tests and
offline runs use ``ReplayAnswerer`` over recorded outcomes. Replay mode is
deterministic by construction: no randomness, no clocks, stable item ordering,
and a fail-closed replay file (missing or duplicate recordings raise instead
of silently degrading). Reports carry the provenance the eval rules require —
exact n per slice, mode, git SHA, model ids, and prompt hashes. Quality scores
are computed when the validated expectations are supplied to the report.
"""

from collections.abc import Sequence
from decimal import Decimal
from math import ceil
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from evals.golden import AnswerType, GoldenItem
from evals.loader import load_json_line
from evals.metrics.numeric import numeric_exact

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
    latency_ms: int | None = Field(default=None, ge=0)
    cost_usd: Decimal | None = Field(default=None, ge=0)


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


class ReplayMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["meta"]
    model_ids: tuple[str, ...]
    prompt_hashes: tuple[str, ...]


class ReplayRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["outcome"]
    question: str
    abstained: bool
    answer_text: str | None
    citations: tuple[Citation, ...]
    latency_ms: int | None = Field(default=None, ge=0)
    cost_usd: Decimal | None = Field(default=None, ge=0)


class ReplayAnswerer:
    """Answers from a recorded JSONL file; fails closed on any gap.

    File format: line 1 is the meta record (``kind: meta`` with the recording's
    model ids and prompt hashes); every further line is one recorded outcome
    keyed by exact question text.
    """

    def __init__(self, meta: ReplayMeta, outcomes: dict[str, AskOutcome]) -> None:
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
            meta = ReplayMeta.model_validate(load_json_line(first_raw))
        except ValueError as exc:
            raise ReplayError(
                f"line {first_lineno}: first line must be the meta record "
                f"({{'kind': 'meta', ...}}) — {exc}"
            ) from None
        outcomes: dict[str, AskOutcome] = {}
        for lineno, raw in lines[1:]:
            try:
                record = ReplayRecord.model_validate(load_json_line(raw))
            except ValueError as exc:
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
                latency_ms=record.latency_ms,
                cost_usd=record.cost_usd,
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


def render_report(run: EvalRun, items: Sequence[GoldenItem] | None = None) -> str:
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
    if items is None:
        lines.append("no metrics computed — supply the validated gold items to score")
    else:
        lines.extend(_score_lines(run, items))
    latencies = sorted(
        r.outcome.latency_ms for r in run.results if r.outcome.latency_ms is not None
    )
    costs = [r.outcome.cost_usd for r in run.results if r.outcome.cost_usd is not None]
    if latencies:
        p95 = latencies[ceil(0.95 * len(latencies)) - 1]
        lines.append(f"recorded latency p95={p95} ms (n={len(latencies)})")
    if costs:
        average = sum(costs, Decimal("0")) / len(costs)
        lines.append(f"mean estimated model cost=${average:f} USD (n={len(costs)})")
    return "\n".join(lines) + "\n"


def _score_lines(run: EvalRun, items: Sequence[GoldenItem]) -> list[str]:
    gold = {item.id: item for item in items}
    results = {result.item_id: result.answer_type for result in run.results}
    if len(gold) != len(items) or len(results) != len(run.results):
        raise ReplayError("run or reference dataset contains duplicate item IDs")
    if results != {item.id: item.answer_type for item in items}:
        raise ReplayError("run and reference item IDs or answer types differ")

    numeric_hits = numeric_total = 0
    citation_hits = citation_total = 0
    recall_hits = recall_total = 0
    abstention_hits = abstention_total = 0
    for result in run.results:
        outcome = result.outcome
        item = gold[result.item_id]
        if item.answer_type == "unanswerable":
            abstention_total += 1
            abstention_hits += int(
                outcome.abstained
                and outcome.answer_text is None
                and not outcome.citations
            )
        else:
            numeric_total += 1
            numeric_hits += int(
                not outcome.abstained and numeric_exact(item, outcome.answer_text or "")
            )

        citations = {
            (source.accession, source.section_key) for source in outcome.citations
        }
        if item.accession is not None:
            recall_total += 1
            recall_hits += int(
                not outcome.abstained
                and any(accession == item.accession for accession, _ in citations)
            )
        citation_total += len(citations)
        citation_hits += sum(accession == item.accession for accession, _ in citations)

    return [
        f"numeric exactness={numeric_hits}/{numeric_total}",
        f"filing citation precision={citation_hits}/{citation_total}",
        f"filing citation recall={recall_hits}/{recall_total}",
        f"correct abstention={abstention_hits}/{abstention_total}",
    ]
