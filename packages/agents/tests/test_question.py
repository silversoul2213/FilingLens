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
