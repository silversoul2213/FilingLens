"""CLI: `evals validate` and `evals run` — fail-closed exit codes, report to
stdout, errors to stderr. Unit tests never touch Postgres or live models;
the --check-corpus path is covered by the integration test in test_corpus.py.
Fixture values are SYNTHETIC — never gold answers.
"""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from evals.cli import main

VALID_ITEMS: list[dict[str, Any]] = [
    {
        "id": "gq-001",
        "answer_type": "numeric",
        "question": "What was Zzzz Corp's revenue in fiscal year 2024?",
        "company": "ZZZZ",
        "fiscal_year": 2024,
        "compare_fiscal_year": None,
        "fiscal_period": "FY",
        "metric": "revenue",
        "expected_value": "123456000000",
        "unit": "USD",
        "accession": "0000000001-24-000001",
        "tolerance": "0",
        "source_note": "synthetic machinery fixture",
        "unanswerable_reason": None,
        "author_hint": None,
    },
    {
        "id": "gq-002",
        "answer_type": "unanswerable",
        "question": "What was Yyyy Corp's revenue in fiscal year 1999?",
        "company": "YYYY",
        "fiscal_year": 1999,
        "compare_fiscal_year": None,
        "fiscal_period": "FY",
        "metric": "revenue",
        "expected_value": None,
        "unit": None,
        "accession": None,
        "tolerance": "0",
        "source_note": None,
        "unanswerable_reason": "company_not_in_corpus",
        "author_hint": None,
    },
]


def write_golden(path: Path, records: list[dict[str, Any]]) -> Path:
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    return path


def write_replay(path: Path) -> Path:
    lines = [
        {"kind": "meta", "model_ids": ["fake-model-2026-01"], "prompt_hashes": []},
        {
            "kind": "outcome",
            "question": VALID_ITEMS[0]["question"],
            "abstained": False,
            "answer_text": "Cited answer [0000000001-24-000001:item_8].",
            "citations": [
                {"accession": "0000000001-24-000001", "section_key": "item_8"}
            ],
        },
        {
            "kind": "outcome",
            "question": VALID_ITEMS[1]["question"],
            "abstained": True,
            "answer_text": None,
            "citations": [],
        },
    ]
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))
    return path


class TestValidateCommand:
    def test_valid_file_exits_zero_and_reports_n(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        golden = write_golden(tmp_path / "golden.jsonl", VALID_ITEMS)

        exit_code = main(["validate", str(golden)])

        out = capsys.readouterr().out
        assert exit_code == 0
        assert "n=2" in out
        assert "numeric=1" in out
        assert "unanswerable=1" in out

    def test_blank_gold_field_exits_nonzero_with_line(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        draft_like = [{**VALID_ITEMS[0], "expected_value": None}]
        golden = write_golden(tmp_path / "golden.jsonl", draft_like)

        exit_code = main(["validate", str(golden)])

        assert exit_code == 1
        assert "line 1" in capsys.readouterr().err

    def test_empty_file_fails_closed(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        golden = tmp_path / "golden.jsonl"
        golden.write_text("")

        exit_code = main(["validate", str(golden)])

        assert exit_code == 1
        assert "empty" in capsys.readouterr().err

    def test_check_corpus_without_database_url_gives_clean_error(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from common.config import get_settings

        get_settings.cache_clear()
        golden = write_golden(tmp_path / "golden.jsonl", VALID_ITEMS)
        monkeypatch.chdir(tmp_path)  # no .env here
        monkeypatch.delenv("DATABASE_URL", raising=False)

        exit_code = main(["validate", str(golden), "--check-corpus"])

        err = capsys.readouterr().err
        assert exit_code == 1
        assert "DATABASE_URL" in err
        assert "Traceback" not in err

    def test_validate_surfaces_nonzero_tolerances(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        items = [{**VALID_ITEMS[0], "tolerance": "0.005"}, VALID_ITEMS[1]]
        golden = write_golden(tmp_path / "golden.jsonl", items)

        exit_code = main(["validate", str(golden)])

        out = capsys.readouterr().out
        assert exit_code == 0
        assert "gq-001=0.005" in out

    def test_validate_silent_when_all_tolerances_zero(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        golden = write_golden(tmp_path / "golden.jsonl", VALID_ITEMS)

        exit_code = main(["validate", str(golden)])

        out = capsys.readouterr().out
        assert exit_code == 0
        assert "tolerance" not in out


class TestRunCommand:
    def test_run_prints_report_and_writes_results(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        golden = write_golden(tmp_path / "golden.jsonl", VALID_ITEMS)
        replay = write_replay(tmp_path / "replay.jsonl")
        out_path = tmp_path / "results.jsonl"

        exit_code = main(
            [
                "run",
                "--golden",
                str(golden),
                "--replay",
                str(replay),
                "--out",
                str(out_path),
                "--git-sha",
                "deadbeef",
            ]
        )

        out = capsys.readouterr().out
        assert exit_code == 0
        assert "mode=replay" in out
        assert "n=2" in out
        assert "deadbeef" in out
        result_lines = out_path.read_text().splitlines()
        assert len(result_lines) == 2
        assert json.loads(result_lines[0])["item_id"] == "gq-001"

    def test_run_fails_closed_when_replay_lacks_a_question(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        golden = write_golden(tmp_path / "golden.jsonl", VALID_ITEMS)
        replay = tmp_path / "replay.jsonl"
        meta = {"kind": "meta", "model_ids": [], "prompt_hashes": []}
        replay.write_text(json.dumps(meta) + "\n")

        exit_code = main(
            ["run", "--golden", str(golden), "--replay", str(replay), "--git-sha", "x"]
        )

        assert exit_code == 1
        assert "not recorded" in capsys.readouterr().err

    def test_run_fails_closed_on_invalid_golden(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        golden = write_golden(
            tmp_path / "golden.jsonl", [{**VALID_ITEMS[0], "accession": None}]
        )
        replay = write_replay(tmp_path / "replay.jsonl")

        exit_code = main(
            ["run", "--golden", str(golden), "--replay", str(replay), "--git-sha", "x"]
        )

        assert exit_code == 1
        assert "accession" in capsys.readouterr().err


def test_record_sends_only_questions_and_can_be_replayed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    golden = write_golden(tmp_path / "golden.jsonl", VALID_ITEMS)
    replay = tmp_path / "replay.jsonl"
    url = "http://localhost:8000/ask"

    with respx.mock:
        route = respx.post(url).mock(
            side_effect=[
                httpx.Response(
                    200,
                    headers={"X-FilingLens-Prompt-Hash": "fixture-hash"},
                    json={
                        "status": "answered",
                        "answer": "Revenue was $123.456 billion.",
                        "meta": {
                            "model": "fixture-model",
                            "latency_ms": 121,
                            "cost_usd": "0.00125",
                        },
                        "citations": [
                            {
                                "accession": "0000000001-24-000001",
                                "section_key": "item_8",
                            }
                        ],
                    },
                ),
                httpx.Response(
                    200,
                    json={
                        "status": "abstained",
                        "answer": None,
                        "meta": {"model": None, "latency_ms": 5, "cost_usd": "0"},
                        "citations": [],
                    },
                ),
            ]
        )

        assert main(["record", "--golden", str(golden), "--out", str(replay)]) == 0
        assert [json.loads(call.request.content) for call in route.calls] == [
            {"question": item["question"]} for item in VALID_ITEMS
        ]

    assert main(["run", "--golden", str(golden), "--replay", str(replay)]) == 0
    report = capsys.readouterr().out
    assert "fixture-hash" in report
    assert "fixture-model" in report
    assert "numeric exactness=1/1" in report
    assert "correct abstention=1/1" in report

    assert "filing citation recall=1/1" in report
    assert "recorded latency p95=121 ms (n=2)" in report
    assert "mean estimated model cost=$0.000625 USD (n=2)" in report


def test_record_failure_leaves_no_partial_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    golden = write_golden(tmp_path / "golden.jsonl", VALID_ITEMS)
    replay = tmp_path / "replay.jsonl"
    with respx.mock:
        respx.post("http://localhost:8000/ask").mock(return_value=httpx.Response(503))

        assert main(["record", "--golden", str(golden), "--out", str(replay)]) == 1

    assert "gq-001" in capsys.readouterr().err
    assert not replay.exists()


def test_seeded_replay_subset_is_reproducible(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    golden = write_golden(tmp_path / "golden.jsonl", VALID_ITEMS)
    replay = write_replay(tmp_path / "replay.jsonl")
    base = [
        "run",
        "--golden",
        str(golden),
        "--replay",
        str(replay),
        "--git-sha",
        "fixture",
    ]
    args = [*base, "--subset", "1", "--seed", "13"]
    assert main(args) == 0
    first = capsys.readouterr().out
    assert "n=1 total" in first
    assert main(args) == 0
    assert capsys.readouterr().out == first
    assert main([*base, "--subset", "3"]) == 1
    assert "cannot select 3" in capsys.readouterr().err
