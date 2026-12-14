"""Golden-item schema and fail-closed validation.

The golden set is human-authored (SPRINT_PLAN §4.1): every ``expected_value``,
``unit``, ``accession`` and ``source_note`` is pasted by hand from source XBRL.
This module never fills gold fields — it only refuses items that are not fully,
really filled: a missing number or citation, a placeholder, an unanswerable
item carrying a value, a duplicate id, or an empty set all raise
:class:`GoldenValidationError` / pydantic ``ValidationError``. Numbers stay
``str`` in the model (validated Decimal-parseable) so files round-trip
byte-exactly; consumers convert via :meth:`GoldenItem.expected_decimal`.
"""

import re
from collections.abc import Collection, Sequence
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

AnswerType = Literal["numeric", "comparative", "unanswerable"]
# Q4 is deliberately absent: a standalone Q4 is not separately reported (the
# 10-K covers FY); revisit only with a deliberate schema bump.
FiscalPeriod = Literal["FY", "Q1", "Q2", "Q3"]
UnanswerableReason = Literal[
    "company_not_in_corpus",
    "fiscal_year_not_in_corpus",
    "period_granularity_not_in_corpus",
    "metric_not_disclosed",
]

# re.ASCII: \d must not admit unicode digit lookalikes (e.g. fullwidth １).
_ID_RE = re.compile(r"gq-\d{3}", re.ASCII)
_TICKER_RE = re.compile(r"[A-Z]{1,5}")
_METRIC_RE = re.compile(r"[a-z0-9_]+")
# Dashed EDGAR accession, exactly as stored in filings.accession_number.
_ACCESSION_RE = re.compile(r"\d{10}-\d{2}-\d{6}", re.ASCII)
_PLACEHOLDER_ACCESSION = "0000000000-00-000000"
# Exact-match (case-insensitive, stripped) tokens that mark an unfilled field.
_PLACEHOLDER_TOKENS = frozenset(
    {
        "todo",
        "tbd",
        "fixme",
        "xxx",
        "placeholder",
        "fill",
        "fill me",
        "changeme",
        "n/a",
        "na",
        "none",
        "null",
        "?",
        "??",
        "???",
        "-",
        "",
    }
)


class GoldenValidationError(Exception):
    """One or more golden items are invalid; carries every error found."""

    def __init__(self, errors: Sequence[str]) -> None:
        self.errors: tuple[str, ...] = tuple(errors)
        super().__init__("\n".join(self.errors))


def _reject_placeholder(value: str) -> str:
    """A filled string field must hold real content, not a fill-me marker."""
    if value.strip().lower() in _PLACEHOLDER_TOKENS or "<" in value or ">" in value:
        raise ValueError(f"placeholder or empty value {value!r}")
    return value


def _parse_finite_decimal(value: str) -> Decimal:
    try:
        parsed = Decimal(value)
    except InvalidOperation:
        raise ValueError(f"not a Decimal: {value!r}") from None
    if not parsed.is_finite():
        raise ValueError(f"not a finite Decimal: {value!r}")
    return parsed


class GoldenItem(BaseModel):
    """One golden question with an optional second filing for a comparison."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    answer_type: AnswerType
    question: str = Field(min_length=1)
    company: str
    fiscal_year: int = Field(ge=1990, le=2100)
    compare_fiscal_year: int | None = Field(ge=1990, le=2100)
    fiscal_period: FiscalPeriod
    metric: str
    expected_value: str | None
    unit: str | None
    accession: str | None
    tolerance: str
    source_note: str | None
    unanswerable_reason: UnanswerableReason | None
    author_hint: str | None
    compare_accession: str | None = None

    @field_validator("id")
    @classmethod
    def _id_format(cls, v: str) -> str:
        if not _ID_RE.fullmatch(v):
            raise ValueError(f"id must match gq-NNN, got {v!r}")
        return v

    @field_validator("company")
    @classmethod
    def _company_ticker(cls, v: str) -> str:
        if not _TICKER_RE.fullmatch(v):
            raise ValueError(f"company must be a 1-5 letter ticker, got {v!r}")
        return v

    @field_validator("metric")
    @classmethod
    def _metric_label(cls, v: str) -> str:
        if not _METRIC_RE.fullmatch(v):
            raise ValueError(f"metric must be a snake_case label, got {v!r}")
        return v

    @field_validator("expected_value")
    @classmethod
    def _expected_value_is_real_number(cls, v: str | None) -> str | None:
        if v is not None:
            _parse_finite_decimal(v)
        return v

    @field_validator("question", "unit", "source_note")
    @classmethod
    def _filled_means_real_content(cls, v: str | None) -> str | None:
        if v is not None:
            _reject_placeholder(v)
        return v

    @field_validator("accession", "compare_accession")
    @classmethod
    def _accession_format(cls, v: str | None) -> str | None:
        if v is None:
            return v
        if not _ACCESSION_RE.fullmatch(v):
            raise ValueError(f"accession must be dashed EDGAR format, got {v!r}")
        if v == _PLACEHOLDER_ACCESSION:
            raise ValueError("accession is the all-zeros placeholder")
        return v

    @field_validator("tolerance")
    @classmethod
    def _tolerance_non_negative(cls, v: str) -> str:
        if _parse_finite_decimal(v) < 0:
            raise ValueError(f"tolerance must be >= 0, got {v!r}")
        return v

    @model_validator(mode="after")
    def _answer_type_rules(self) -> "GoldenItem":
        if self.compare_accession is not None:
            if self.answer_type != "comparative":
                raise ValueError(
                    "compare_accession is only allowed on comparative items"
                )
            if self.compare_accession == self.accession:
                raise ValueError("compare_accession must identify a different filing")
        if self.answer_type == "unanswerable":
            filled = [
                name
                for name in ("expected_value", "unit", "accession")
                if getattr(self, name) is not None
            ]
            if filled:
                raise ValueError(
                    "unanswerable item must keep gold fields null, but has: "
                    + ", ".join(filled)
                )
            if self.unanswerable_reason is None:
                raise ValueError("unanswerable item requires unanswerable_reason")
            if self.compare_fiscal_year is not None:
                raise ValueError("unanswerable item must not set compare_fiscal_year")
            return self

        missing = [
            name
            for name in ("expected_value", "unit", "accession")
            if getattr(self, name) is None
        ]
        if missing:
            raise ValueError(
                "answerable item is missing gold field(s): " + ", ".join(missing)
            )
        if self.unanswerable_reason is not None:
            raise ValueError(
                "unanswerable_reason is only allowed on unanswerable items"
            )
        if self.answer_type == "comparative":
            if self.compare_fiscal_year is None:
                raise ValueError("comparative item requires compare_fiscal_year")
            if self.compare_fiscal_year >= self.fiscal_year:
                raise ValueError("compare_fiscal_year must be earlier than fiscal_year")
        elif self.compare_fiscal_year is not None:
            raise ValueError("numeric item must not set compare_fiscal_year")
        return self

    def expected_accessions(self) -> frozenset[str]:
        """Distinct filings required by the human-authored reference."""
        return frozenset(
            accession
            for accession in (self.accession, self.compare_accession)
            if accession is not None
        )

    def expected_decimal(self) -> Decimal:
        """The gold value as ``Decimal`` (answerable items only)."""
        if self.expected_value is None:
            raise ValueError(f"{self.id} has no expected_value (unanswerable)")
        return Decimal(self.expected_value)


def validate_items(items: Sequence[GoldenItem]) -> None:
    """Set-level fail-closed checks: non-empty, unique ids, unique questions.

    Question text must be unique because replay recordings are keyed by exact
    question text — a shared question would silently count one recorded
    outcome under two item ids.
    """
    errors: list[str] = []
    if not items:
        errors.append("golden set is empty — refusing to proceed (fail closed)")
    seen_ids: set[str] = set()
    seen_questions: set[str] = set()
    for item in items:
        if item.id in seen_ids:
            errors.append(f"duplicate item id: {item.id}")
        seen_ids.add(item.id)
        if item.question in seen_questions:
            errors.append(f"duplicate question text on {item.id}")
        seen_questions.add(item.question)
    if errors:
        raise GoldenValidationError(errors)


def verify_accessions_in_corpus(
    items: Sequence[GoldenItem], corpus_accessions: Collection[str]
) -> None:
    """Every cited accession must be a filing actually in the corpus.

    Pure: callers fetch the corpus accession set (see ``evals.corpus``) so unit
    tests never touch Postgres. Unanswerable items cite nothing and are exempt.
    """
    errors = [
        f"{item.id}: accession {accession} is not a filing in the corpus"
        for item in items
        for accession in sorted(item.expected_accessions())
        if accession not in corpus_accessions
    ]
    if errors:
        raise GoldenValidationError(errors)
