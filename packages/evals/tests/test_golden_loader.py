"""Fail-closed JSONL loader for the golden set: refuses empty/partial files,
round-trips what it accepts byte-for-byte on re-dump.

Fixture values are SYNTHETIC (ticker ZZZZ, fake accessions) — machinery test
data, never gold answers.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from evals.golden import GoldenValidationError
from evals.loader import dump_golden, load_golden

VALID_NUMERIC: dict[str, Any] = {
    "id": "gq-001",
    "answer_type": "numeric",
    "question": "What was Zzzz Corp's total revenue in fiscal year 2024?",
    "company": "ZZZZ",
    "fiscal_year": 2024,
    "compare_fiscal_year": None,
    "fiscal_period": "FY",
    "metric": "revenue",
    "expected_value": "123456000000.07",
    "unit": "USD",
    "accession": "0000000001-24-000001",
    "tolerance": "0",
    "source_note": "companyconcept us-gaap/Revenues.json, entry end 2024-12-31",
    "unanswerable_reason": None,
    "author_hint": None,
}

VALID_UNANSWERABLE: dict[str, Any] = {
    **VALID_NUMERIC,
    "id": "gq-002",
    "answer_type": "unanswerable",
    "question": "What was Yyyy Corp's total revenue in fiscal year 1999?",
    "company": "YYYY",
    "fiscal_year": 1999,
    "expected_value": None,
    "unit": None,
    "accession": None,
    "source_note": None,
    "unanswerable_reason": "company_not_in_corpus",
}


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> Path:
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    return path


class TestFailClosed:
    def test_empty_file_rejected(self, tmp_path: Path) -> None:
        golden = tmp_path / "golden.jsonl"
        golden.write_text("")

        with pytest.raises(GoldenValidationError, match="empty"):
            load_golden(golden)

    def test_whitespace_only_file_rejected(self, tmp_path: Path) -> None:
        golden = tmp_path / "golden.jsonl"
        golden.write_text("\n  \n\n")

        with pytest.raises(GoldenValidationError, match="empty"):
            load_golden(golden)

    def test_missing_file_rejected(self, tmp_path: Path) -> None:
        with pytest.raises(GoldenValidationError, match="no such file"):
            load_golden(tmp_path / "does_not_exist.jsonl")

    def test_invalid_json_line_rejected_with_line_number(self, tmp_path: Path) -> None:
        golden = tmp_path / "golden.jsonl"
        golden.write_text(json.dumps(VALID_NUMERIC) + "\nnot json{\n")

        with pytest.raises(GoldenValidationError, match="line 2"):
            load_golden(golden)

    def test_blank_gold_field_rejected_with_line_and_id(self, tmp_path: Path) -> None:
        draft_like = {**VALID_NUMERIC, "expected_value": None}
        golden = write_jsonl(tmp_path / "golden.jsonl", [draft_like])

        with pytest.raises(GoldenValidationError, match="line 1"):
            load_golden(golden)

    def test_duplicate_ids_across_lines_rejected(self, tmp_path: Path) -> None:
        golden = write_jsonl(tmp_path / "golden.jsonl", [VALID_NUMERIC, VALID_NUMERIC])

        with pytest.raises(GoldenValidationError, match="gq-001"):
            load_golden(golden)

    def test_all_bad_lines_reported_not_just_the_first(self, tmp_path: Path) -> None:
        bad_one = {**VALID_NUMERIC, "expected_value": None}
        bad_two = {**VALID_UNANSWERABLE, "unanswerable_reason": None}
        golden = write_jsonl(tmp_path / "golden.jsonl", [bad_one, bad_two])

        with pytest.raises(GoldenValidationError) as excinfo:
            load_golden(golden)

        assert "line 1" in str(excinfo.value)
        assert "line 2" in str(excinfo.value)


class TestRoundTrip:
    def test_load_dump_load_round_trips_items(self, tmp_path: Path) -> None:
        golden = write_jsonl(
            tmp_path / "golden.jsonl", [VALID_NUMERIC, VALID_UNANSWERABLE]
        )
        items = load_golden(golden)

        redumped = tmp_path / "redumped.jsonl"
        redumped.write_text(dump_golden(items))

        assert load_golden(redumped) == items

    def test_dump_load_dump_is_byte_stable(self, tmp_path: Path) -> None:
        golden = write_jsonl(
            tmp_path / "golden.jsonl", [VALID_NUMERIC, VALID_UNANSWERABLE]
        )
        items = load_golden(golden)

        first = dump_golden(items)
        second_path = tmp_path / "second.jsonl"
        second_path.write_text(first)
        second = dump_golden(load_golden(second_path))

        assert first == second

    def test_decimal_text_preserved_verbatim(self, tmp_path: Path) -> None:
        golden = write_jsonl(tmp_path / "golden.jsonl", [VALID_NUMERIC])

        items = load_golden(golden)

        assert items[0].expected_value == "123456000000.07"
        assert '"123456000000.07"' in dump_golden(items)

    def test_load_preserves_file_order(self, tmp_path: Path) -> None:
        golden = write_jsonl(
            tmp_path / "golden.jsonl", [VALID_UNANSWERABLE, VALID_NUMERIC]
        )

        items = load_golden(golden)

        assert [i.id for i in items] == ["gq-002", "gq-001"]

    def test_non_ascii_question_round_trips(self, tmp_path: Path) -> None:
        item = {
            **VALID_NUMERIC,
            "question": "What was Zzzz Corp's café segment revenue in FY2024?",
        }
        golden = write_jsonl(tmp_path / "golden.jsonl", [item])

        items = load_golden(golden)

        assert "café" in items[0].question
        assert "café" in dump_golden(items)


class TestReviewHardening:
    """Findings from the eval-auditor pass (pre-promotion)."""

    def test_duplicate_json_key_in_line_rejected(self, tmp_path: Path) -> None:
        raw = json.dumps(VALID_NUMERIC).replace(
            '"tolerance"', '"expected_value": "999", "tolerance"', 1
        )
        golden = tmp_path / "golden.jsonl"
        golden.write_text(raw + "\n", encoding="utf-8")

        with pytest.raises(GoldenValidationError, match="duplicate key"):
            load_golden(golden)
