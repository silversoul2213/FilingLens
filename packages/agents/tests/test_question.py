from agents.question import scope_question
from common.retrieval_types import SearchFilters


def test_verified_annual_lookup_only_retrieves_annual_filings() -> None:
    scope = scope_question(
        "What was Apple's annual revenue in FY2026?", SearchFilters()
    )
    assert scope.lookup is not None
    assert scope.filters.form_type == "10-K"
    quarterly = scope_question(
        "What was Apple's revenue in FY2026?", SearchFilters(form_type="10-Q")
    )
    assert quarterly.lookup is None
    assert quarterly.filters.form_type == "10-Q"


def test_resolves_new_corpus_issuer_by_name() -> None:
    scope = scope_question("What was ServiceNow's revenue in FY2025?", SearchFilters())
    assert scope.lookup is not None
    assert scope.lookup.ticker == "NOW"
    assert scope.filters == SearchFilters(
        ticker="NOW", fiscal_year=2025, form_type="10-K"
    )


def test_now_adverb_cannot_override_the_issuer_filter() -> None:
    scope = scope_question(
        "Now show me Oracle's net income in FY2025?", SearchFilters(ticker="ORCL")
    )
    assert not scope.conflicts
    assert scope.lookup is not None and scope.lookup.ticker == "ORCL"
    capped = scope_question("What was NOW revenue in FY2025?", SearchFilters())
    assert capped.lookup is not None and capped.lookup.ticker == "NOW"
