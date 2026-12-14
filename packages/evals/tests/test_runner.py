"""Deterministic eval runner: Answerer protocol, replay mode, per-slice report.

Rules (.claude/rules/evals.md): the runner is deterministic in replay mode —
two consecutive replay runs produce identical reports (asserted here); reports
always carry exact n per slice, mode, git SHA, prompt hashes, and model ids.
No metrics are computed yet (Phase 3 metric functions land separately) and the
report says so. Fixture values are SYNTHETIC — never gold answers.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from evals.golden import GoldenItem
from evals.runner import (
    AskOutcome,
    Citation,
    ReplayAnswerer,
    ReplayError,
    render_report,
    run_golden,
)


def make_items() -> tuple[GoldenItem, ...]:
    """One item per slice: numeric, comparative, unanswerable."""
    base: dict[str, Any] = {
        "fiscal_period": "FY",
        "tolerance": "0",
        "unanswerable_reason": None,
        "author_hint": None,
        "compare_fiscal_year": None,
        "source_note": "synthetic machinery fixture",
    }
    return (
        GoldenItem.model_validate(
            {
                **base,
                "id": "gq-001",
                "answer_type": "numeric",
                "question": "What was Zzzz Corp's revenue in fiscal year 2024?",
                "company": "ZZZZ",
                "fiscal_year": 2024,
                "metric": "revenue",
                "expected_value": "123456000000",
                "unit": "USD",
                "accession": "0000000001-24-000001",
            }
        ),
        GoldenItem.model_validate(
            {
                **base,
                "id": "gq-002",
                "answer_type": "comparative",
                "question": (
                    "By how much did Zzzz Corp's revenue change from fiscal"
                    " year 2025 to fiscal year 2026?"
                ),
                "company": "ZZZZ",
                "fiscal_year": 2026,
                "compare_fiscal_year": 2025,
                "metric": "revenue",
                "expected_value": "-987654321",
                "unit": "USD",
                "accession": "0000000001-26-000002",
            }
        ),
        GoldenItem.model_validate(
            {
                **base,
                "id": "gq-003",
                "answer_type": "unanswerable",
                "question": "What was Yyyy Corp's revenue in fiscal year 1999?",
                "company": "YYYY",
                "fiscal_year": 1999,
                "metric": "revenue",
                "expected_value": None,
                "unit": None,
                "accession": None,
                "source_note": None,
                "unanswerable_reason": "company_not_in_corpus",
            }
        ),
    )


def make_outcomes() -> dict[str, AskOutcome]:
    items = make_items()
    return {
        items[0].question: AskOutcome(
            abstained=False,
            answer_text="Revenue was $123,456,000,000 [0000000001-24-000001:item_8].",
            citations=(
                Citation(accession="0000000001-24-000001", section_key="item_8"),
            ),
        ),
        items[1].question: AskOutcome(
            abstained=False,
            answer_text="It fell [0000000001-26-000002:item_7].",
            citations=(
                Citation(accession="0000000001-26-000002", section_key="item_7"),
            ),
        ),
        items[2].question: AskOutcome(abstained=True, answer_text=None, citations=()),
    }


class FakeAnswerer:
    """Deterministic Answerer: outcomes keyed by exact question text."""

    def __init__(self, outcomes: dict[str, AskOutcome]) -> None:
        self._outcomes = outcomes

    async def ask(self, question: str) -> AskOutcome:
        return self._outcomes[question]


def write_replay_file(
    path: Path,
    outcomes: dict[str, AskOutcome],
    *,
    meta: dict[str, Any] | None = None,
) -> Path:
    lines = [
        json.dumps(
            meta
            if meta is not None
            else {
                "kind": "meta",
                "model_ids": ["fake-model-2026-01"],
                "prompt_hashes": ["sha256:aaaa1111"],
            }
        )
    ]
    lines += [
        json.dumps(
            {
                "kind": "outcome",
                "question": question,
                "abstained": outcome.abstained,
                "answer_text": outcome.answer_text,
                "citations": [c.model_dump() for c in outcome.citations],
            }
        )
        for question, outcome in outcomes.items()
    ]
    path.write_text("".join(line + "\n" for line in lines))
    return path


class TestRunGolden:
    async def test_results_follow_item_order(self) -> None:
        items = make_items()
        answerer = FakeAnswerer(make_outcomes())

        run = await run_golden(
            items,
            answerer,
            mode="replay",
            git_sha="deadbeef",
            model_ids=("fake-model-2026-01",),
            prompt_hashes=("sha256:aaaa1111",),
        )

        assert [r.item_id for r in run.results] == ["gq-001", "gq-002", "gq-003"]

    async def test_outcomes_recorded_per_item(self) -> None:
        items = make_items()
        answerer = FakeAnswerer(make_outcomes())

        run = await run_golden(
            items,
            answerer,
            mode="replay",
            git_sha="deadbeef",
            model_ids=(),
            prompt_hashes=(),
        )

        assert run.results[0].outcome.abstained is False
        assert run.results[0].outcome.citations[0].section_key == "item_8"
        assert run.results[2].outcome.abstained is True


class TestReport:
    async def _run(self) -> str:
        run = await run_golden(
            make_items(),
            FakeAnswerer(make_outcomes()),
            mode="replay",
            git_sha="deadbeef",
            model_ids=("fake-model-2026-01",),
            prompt_hashes=("sha256:aaaa1111",),
        )
        return render_report(run)

    async def test_exact_n_per_slice_and_total(self) -> None:
        report = await self._run()

        assert "n=3" in report
        for slice_name in ("numeric", "comparative", "unanswerable"):
            (line,) = [
                ln for ln in report.splitlines() if ln.lstrip().startswith(slice_name)
            ]
            assert "n=1" in line

    async def test_abstention_counted_per_slice(self) -> None:
        report = await self._run()

        lines = report.splitlines()
        (line,) = [ln for ln in lines if ln.lstrip().startswith("unanswerable")]
        assert "abstained=1" in line
        (line,) = [ln for ln in lines if ln.lstrip().startswith("numeric")]
        assert "abstained=0" in line

    async def test_provenance_fields_present(self) -> None:
        report = await self._run()

        assert "mode=replay" in report
        assert "deadbeef" in report
        assert "fake-model-2026-01" in report
        assert "sha256:aaaa1111" in report

    async def test_report_admits_no_metrics_computed(self) -> None:
        report = await self._run()

        assert "no metrics computed" in report


class TestReplayDeterminism:
    async def test_two_consecutive_replay_runs_produce_identical_reports(
        self, tmp_path: Path
    ) -> None:
        items = make_items()
        replay = write_replay_file(tmp_path / "replay.jsonl", make_outcomes())

        reports = []
        runs = []
        for _ in range(2):
            answerer = ReplayAnswerer.from_jsonl(replay)
            run = await run_golden(
                items,
                answerer,
                mode="replay",
                git_sha="deadbeef",
                model_ids=answerer.model_ids,
                prompt_hashes=answerer.prompt_hashes,
            )
            runs.append(run)
            reports.append(render_report(run))

        assert runs[0] == runs[1]
        assert reports[0] == reports[1]


class TestReplayAnswererFailsClosed:
    def test_missing_file_rejected(self, tmp_path: Path) -> None:
        with pytest.raises(ReplayError, match="no such file"):
            ReplayAnswerer.from_jsonl(tmp_path / "missing.jsonl")

    def test_empty_file_rejected(self, tmp_path: Path) -> None:
        replay = tmp_path / "replay.jsonl"
        replay.write_text("")

        with pytest.raises(ReplayError, match="empty"):
            ReplayAnswerer.from_jsonl(replay)

    def test_missing_meta_line_rejected(self, tmp_path: Path) -> None:
        replay = tmp_path / "replay.jsonl"
        record = {
            "kind": "outcome",
            "question": "q?",
            "abstained": True,
            "answer_text": None,
            "citations": [],
        }
        replay.write_text(json.dumps(record) + "\n")

        with pytest.raises(ReplayError, match="meta"):
            ReplayAnswerer.from_jsonl(replay)

    def test_duplicate_question_rejected(self, tmp_path: Path) -> None:
        outcome = AskOutcome(abstained=True, answer_text=None, citations=())
        replay = tmp_path / "replay.jsonl"
        meta = {"kind": "meta", "model_ids": [], "prompt_hashes": []}
        record = {
            "kind": "outcome",
            "question": "q?",
            "abstained": outcome.abstained,
            "answer_text": None,
            "citations": [],
        }
        replay.write_text(
            "\n".join([json.dumps(meta), json.dumps(record), json.dumps(record)]) + "\n"
        )

        with pytest.raises(ReplayError, match="duplicate"):
            ReplayAnswerer.from_jsonl(replay)

    async def test_unknown_question_at_ask_time_rejected(self, tmp_path: Path) -> None:
        replay = write_replay_file(tmp_path / "replay.jsonl", make_outcomes())
        answerer = ReplayAnswerer.from_jsonl(replay)

        with pytest.raises(ReplayError, match="not recorded"):
            await answerer.ask("A question that was never recorded?")


async def test_score_counts_unsupported_numeric_and_correct_abstention() -> None:
    items = make_items()
    outcomes = make_outcomes()
    run = await run_golden(
        items,
        FakeAnswerer(outcomes),
        mode="replay",
        git_sha="fixture",
        model_ids=(),
        prompt_hashes=(),
    )

    report = render_report(run, items)

    assert "numeric exactness=1/2" in report
    assert "filing citation precision=2/2" in report
    assert "correct abstention=1/1" in report


@pytest.mark.parametrize(
    ("text", "tolerance", "expected"),
    [
        ("Revenue was $123.456 billion.", "0", True),
        ("Revenue was $123.456 million.", "0", False),
        ("Revenue was $123.46 billion.", "0.0001", True),
        ("Revenue was $123.46 billion.", "0", False),
        ("Revenue was $123.456 billion per share.", "0", False),
        ("Revenue was $123.456 billion, up from $110 billion.", "0", False),
        ("Revenue was ($123.456 billion).", "0", False),
        ("Revenue was C$123.456 billion.", "0", False),
        ("Revenue was $123.456 billion–125 billion.", "0", False),
    ],
)
async def test_numeric_score_respects_scale_unit_precision_and_ambiguity(
    text: str,
    tolerance: str,
    expected: bool,
) -> None:
    item = make_items()[0].model_copy(update={"tolerance": tolerance})
    outcome = AskOutcome(abstained=False, answer_text=text, citations=())
    run = await run_golden(
        (item,),
        FakeAnswerer({item.question: outcome}),
        mode="replay",
        git_sha="fixture",
        model_ids=(),
        prompt_hashes=(),
    )

    report = render_report(run, (item,))

    assert f"numeric exactness={int(expected)}/1" in report


def test_replay_rejects_duplicate_json_keys(tmp_path: Path) -> None:
    path = tmp_path / "replay.jsonl"
    path.write_text(
        '{"kind":"meta","model_ids":[],"model_ids":["wrong"],"prompt_hashes":[]}\n'
    )

    with pytest.raises(ReplayError, match="duplicate key"):
        ReplayAnswerer.from_jsonl(path)


async def test_report_rejects_duplicate_results() -> None:
    items = make_items()
    run = await run_golden(
        items,
        FakeAnswerer(make_outcomes()),
        mode="replay",
        git_sha="fixture",
        model_ids=(),
        prompt_hashes=(),
    )
    duplicate = run.model_copy(update={"results": (*run.results, run.results[0])})

    with pytest.raises(ReplayError, match="duplicate"):
        render_report(duplicate, items)


@pytest.mark.parametrize(
    ("include_base", "expected_recall"), [(False, "1/2"), (True, "2/2")]
)
async def test_comparative_recall_counts_distinct_reference_filings(
    include_base: bool, expected_recall: str
) -> None:
    base_accession = "0000000001-25-000001"
    item = GoldenItem.model_validate(
        {**make_items()[1].model_dump(), "compare_accession": base_accession}
    )
    outcomes = make_outcomes()
    if include_base:
        outcome = outcomes[item.question]
        assert item.accession is not None
        outcomes[item.question] = AskOutcome(
            abstained=False,
            answer_text="-$987,654,321",
            citations=(
                *outcome.citations,
                Citation(accession=base_accession, section_key="item_8"),
                Citation(accession=item.accession, section_key="item_8"),
            ),
        )
    run = await run_golden(
        (item,),
        FakeAnswerer(outcomes),
        mode="replay",
        git_sha="fixture",
        model_ids=(),
        prompt_hashes=(),
    )

    assert f"filing citation recall={expected_recall}" in render_report(run, (item,))
    if include_base:
        assert "filing citation precision=3/3" in render_report(run, (item,))
