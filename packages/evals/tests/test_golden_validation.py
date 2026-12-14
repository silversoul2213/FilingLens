"""Fail-closed golden-item validation (Day-2 Track B, SPRINT_PLAN §4.1).

The golden set is human-authored; this machinery only refuses to accept an
item that is not fully, really filled. Every fixture value below is SYNTHETIC
(ticker ZZZZ, obviously fake accessions) — test data for the machinery, never
gold answers.
"""

from typing import Any

import pytest
from pydantic import ValidationError

from evals.golden import (
    GoldenItem,
    GoldenValidationError,
    validate_items,
    verify_accessions_in_corpus,
)


def numeric_item(**overrides: Any) -> dict[str, Any]:
    """A fully-filled, well-formed numeric item; tests override one field each."""
    item: dict[str, Any] = {
        "id": "gq-001",
        "answer_type": "numeric",
        "question": "What was Zzzz Corp's total revenue in fiscal year 2024?",
        "company": "ZZZZ",
        "fiscal_year": 2024,
        "compare_fiscal_year": None,
        "fiscal_period": "FY",
        "metric": "revenue",
        "expected_value": "123456000000",
        "unit": "USD",
        "accession": "0000000001-24-000001",
        "tolerance": "0",
        "source_note": "companyconcept us-gaap/Revenues.json, entry end 2024-12-31",
        "unanswerable_reason": None,
        "author_hint": None,
    }
    item.update(overrides)
    return item


def comparative_item(**overrides: Any) -> dict[str, Any]:
    """A well-formed comparative item spanning a January fiscal-year end
    (fiscal != calendar), anchored on the later filing."""
    item = numeric_item(
        id="gq-002",
        answer_type="comparative",
        question=(
            "By how much did Zzzz Corp's revenue change from fiscal year 2025"
            " to fiscal year 2026?"
        ),
        fiscal_year=2026,
        compare_fiscal_year=2025,
        expected_value="-987654321",
        accession="0000000001-26-000002",
    )
    item.update(overrides)
    return item


def unanswerable_item(**overrides: Any) -> dict[str, Any]:
    """A well-formed unanswerable item: gold fields stay null forever."""
    item = numeric_item(
        id="gq-003",
        answer_type="unanswerable",
        question="What was Yyyy Corp's total revenue in fiscal year 1999?",
        company="YYYY",
        fiscal_year=1999,
        expected_value=None,
        unit=None,
        accession=None,
        source_note=None,
        unanswerable_reason="company_not_in_corpus",
    )
    item.update(overrides)
    return item


class TestWellFormedItemsPass:
    def test_numeric_item_passes(self) -> None:
        item = GoldenItem.model_validate(numeric_item())

        assert item.id == "gq-001"
        assert item.expected_value == "123456000000"

    def test_comparative_item_passes(self) -> None:
        item = GoldenItem.model_validate(comparative_item())

        assert item.compare_fiscal_year == 2025

    def test_unanswerable_item_passes(self) -> None:
        item = GoldenItem.model_validate(unanswerable_item())

        assert item.expected_value is None
        assert item.unanswerable_reason == "company_not_in_corpus"

    def test_negative_delta_expected_value_is_a_real_number(self) -> None:
        item = GoldenItem.model_validate(comparative_item())

        assert item.expected_value == "-987654321"


class TestMissingGoldFieldsRejected:
    """An answerable item without a real number or citation must be rejected."""

    @pytest.mark.parametrize("field", ["expected_value", "unit", "accession"])
    def test_numeric_item_missing_gold_field_rejected(self, field: str) -> None:
        with pytest.raises(ValidationError, match=field):
            GoldenItem.model_validate(numeric_item(**{field: None}))

    @pytest.mark.parametrize("field", ["expected_value", "unit", "accession"])
    def test_comparative_item_missing_gold_field_rejected(self, field: str) -> None:
        with pytest.raises(ValidationError, match=field):
            GoldenItem.model_validate(comparative_item(**{field: None}))


class TestPlaceholdersRejected:
    def test_placeholder_expected_value_rejected(self) -> None:
        with pytest.raises(ValidationError, match="expected_value"):
            GoldenItem.model_validate(numeric_item(expected_value="TODO"))

    def test_non_finite_expected_value_rejected(self) -> None:
        with pytest.raises(ValidationError, match="expected_value"):
            GoldenItem.model_validate(numeric_item(expected_value="NaN"))

    def test_empty_expected_value_rejected(self) -> None:
        with pytest.raises(ValidationError, match="expected_value"):
            GoldenItem.model_validate(numeric_item(expected_value=""))

    @pytest.mark.parametrize("unit", ["TBD", "todo", "n/a", "???", "<fill me>", " "])
    def test_placeholder_unit_rejected(self, unit: str) -> None:
        with pytest.raises(ValidationError, match="unit"):
            GoldenItem.model_validate(numeric_item(unit=unit))

    def test_all_zeros_accession_rejected_as_placeholder(self) -> None:
        with pytest.raises(ValidationError, match="accession"):
            GoldenItem.model_validate(numeric_item(accession="0000000000-00-000000"))

    @pytest.mark.parametrize("note", ["TBD", "<fill>", "  "])
    def test_placeholder_source_note_rejected(self, note: str) -> None:
        with pytest.raises(ValidationError, match="source_note"):
            GoldenItem.model_validate(numeric_item(source_note=note))


class TestStructuralRulesRejected:
    @pytest.mark.parametrize(
        "accession",
        ["320193-23-106", "0000000001_24_000001", "0000000001-24-00001", "x"],
    )
    def test_malformed_accession_rejected(self, accession: str) -> None:
        with pytest.raises(ValidationError, match="accession"):
            GoldenItem.model_validate(numeric_item(accession=accession))

    def test_unanswerable_with_filled_value_rejected(self) -> None:
        with pytest.raises(ValidationError, match="unanswerable"):
            GoldenItem.model_validate(unanswerable_item(expected_value="123456000000"))

    def test_unanswerable_with_filled_accession_rejected(self) -> None:
        with pytest.raises(ValidationError, match="unanswerable"):
            GoldenItem.model_validate(
                unanswerable_item(accession="0000000001-24-000001")
            )

    def test_unanswerable_missing_reason_rejected(self) -> None:
        with pytest.raises(ValidationError, match="unanswerable_reason"):
            GoldenItem.model_validate(unanswerable_item(unanswerable_reason=None))

    def test_answerable_with_reason_rejected(self) -> None:
        with pytest.raises(ValidationError, match="unanswerable_reason"):
            GoldenItem.model_validate(
                numeric_item(unanswerable_reason="metric_not_disclosed")
            )

    def test_comparative_missing_compare_year_rejected(self) -> None:
        with pytest.raises(ValidationError, match="compare_fiscal_year"):
            GoldenItem.model_validate(comparative_item(compare_fiscal_year=None))

    def test_comparative_year_not_earlier_than_anchor_rejected(self) -> None:
        with pytest.raises(ValidationError, match="compare_fiscal_year"):
            GoldenItem.model_validate(comparative_item(compare_fiscal_year=2026))

    def test_numeric_with_compare_year_rejected(self) -> None:
        with pytest.raises(ValidationError, match="compare_fiscal_year"):
            GoldenItem.model_validate(numeric_item(compare_fiscal_year=2023))

    def test_negative_tolerance_rejected(self) -> None:
        with pytest.raises(ValidationError, match="tolerance"):
            GoldenItem.model_validate(numeric_item(tolerance="-0.01"))

    def test_non_decimal_tolerance_rejected(self) -> None:
        with pytest.raises(ValidationError, match="tolerance"):
            GoldenItem.model_validate(numeric_item(tolerance="exact"))

    def test_unknown_field_rejected(self) -> None:
        with pytest.raises(ValidationError, match="extra"):
            GoldenItem.model_validate(numeric_item(surprise="boo"))

    def test_bad_id_format_rejected(self) -> None:
        with pytest.raises(ValidationError, match="id"):
            GoldenItem.model_validate(numeric_item(id="question-1"))


class TestSetLevelValidation:
    def test_duplicate_ids_rejected(self) -> None:
        items = [
            GoldenItem.model_validate(numeric_item()),
            GoldenItem.model_validate(numeric_item(question="Twice the same id?")),
        ]

        with pytest.raises(GoldenValidationError, match="gq-001"):
            validate_items(items)

    def test_empty_set_fails_closed(self) -> None:
        with pytest.raises(GoldenValidationError, match="empty"):
            validate_items([])

    def test_valid_set_passes(self) -> None:
        items = [
            GoldenItem.model_validate(numeric_item()),
            GoldenItem.model_validate(comparative_item()),
            GoldenItem.model_validate(unanswerable_item()),
        ]

        validate_items(items)  # must not raise


class TestCorpusCheck:
    def test_accession_not_in_corpus_rejected(self) -> None:
        items = [GoldenItem.model_validate(numeric_item())]

        with pytest.raises(GoldenValidationError, match="0000000001-24-000001"):
            verify_accessions_in_corpus(items, frozenset({"0000000009-24-000009"}))

    def test_accessions_in_corpus_pass(self) -> None:
        items = [
            GoldenItem.model_validate(numeric_item()),
            GoldenItem.model_validate(unanswerable_item()),  # null accession: exempt
        ]

        verify_accessions_in_corpus(
            items, frozenset({"0000000001-24-000001"})
        )  # must not raise

    def test_all_errors_reported_with_item_ids(self) -> None:
        items = [
            GoldenItem.model_validate(numeric_item()),
            GoldenItem.model_validate(
                comparative_item(accession="0000000001-26-000002")
            ),
        ]

        with pytest.raises(GoldenValidationError) as excinfo:
            verify_accessions_in_corpus(items, frozenset())

        assert "gq-001" in str(excinfo.value)
        assert "gq-002" in str(excinfo.value)


class TestReviewHardening:
    """Findings from the eval-auditor + code-reviewer pass (pre-promotion)."""

    def test_unicode_digit_id_rejected(self) -> None:
        with pytest.raises(ValidationError, match="id"):
            GoldenItem.model_validate(numeric_item(id="gq-００１"))

    def test_unicode_digit_accession_rejected(self) -> None:
        with pytest.raises(ValidationError, match="accession"):
            GoldenItem.model_validate(numeric_item(accession="000000000１-24-000001"))

    def test_placeholder_question_rejected(self) -> None:
        with pytest.raises(ValidationError, match="question"):
            GoldenItem.model_validate(numeric_item(question="TODO"))

    def test_duplicate_question_text_rejected(self) -> None:
        items = [
            GoldenItem.model_validate(numeric_item()),
            GoldenItem.model_validate(numeric_item(id="gq-004")),
        ]

        with pytest.raises(GoldenValidationError, match="duplicate question"):
            validate_items(items)

    def test_json_number_expected_value_rejected_must_be_string(self) -> None:
        """Pins 'money is Decimal, never float': a JSON number must not coerce."""
        with pytest.raises(ValidationError, match="expected_value"):
            GoldenItem.model_validate(numeric_item(expected_value=123456000000.07))

    def test_json_number_tolerance_rejected_must_be_string(self) -> None:
        with pytest.raises(ValidationError, match="tolerance"):
            GoldenItem.model_validate(numeric_item(tolerance=0))


def test_comparative_accession_must_exist_in_the_corpus() -> None:
    old = "0000000001-25-000001"
    current = "0000000001-26-000002"
    item = GoldenItem.model_validate(comparative_item(compare_accession=old))

    verify_accessions_in_corpus((item,), {old, current})
    with pytest.raises(GoldenValidationError, match=old):
        verify_accessions_in_corpus((item,), {current})


@pytest.mark.parametrize("bad", ["0000000001-26-000002", "0000000000-00-000000"])
def test_comparative_accession_requires_a_distinct_real_filing(bad: str) -> None:
    with pytest.raises(ValidationError):
        GoldenItem.model_validate(comparative_item(compare_accession=bad))
