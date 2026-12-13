"""discover_filings — parse SEC submissions JSON into 10-K ParsedFiling rows.

Offline against a trimmed real AAPL submissions slice (see fixtures/README.md).
Expected values (accessions, dates, doc names) are read straight from SEC, not
from the parser; the primary-doc URL for accession 0000320193-23-000106 was
verified to return HTTP 200 during fixture recording.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from ingestion.submissions import ParsedFiling, discover_filings
from ingestion.universe import company_for

FIXTURES = Path(__file__).parent / "fixtures"
ARCHIVES = "https://www.sec.gov/Archives"


def _aapl_submissions() -> str:
    return (FIXTURES / "submissions_aapl.json").read_text()


def test_discover_filings_returns_only_10k_filings() -> None:
    filings = discover_filings(
        company_for("AAPL"), _aapl_submissions(), archives_base_url=ARCHIVES
    )

    # The 10-Q and 8-K in the fixture are excluded; only the two 10-Ks remain.
    assert [f.form_type for f in filings] == ["10-K", "10-K"]
    assert {f.accession_number for f in filings} == {
        "0000320193-24-000123",
        "0000320193-23-000106",
    }


def test_discover_filings_maps_fy2023_fields_exactly() -> None:
    filings = discover_filings(
        company_for("AAPL"), _aapl_submissions(), archives_base_url=ARCHIVES
    )
    fy2023 = next(f for f in filings if f.accession_number == "0000320193-23-000106")

    assert fy2023 == ParsedFiling(
        cik="0000320193",
        ticker="AAPL",
        accession_number="0000320193-23-000106",
        form_type="10-K",
        fiscal_year=2023,
        fiscal_period="FY",
        filed_date=date(2023, 11, 3),
        period_end_date=date(2023, 9, 30),
        primary_doc_url=(
            "https://www.sec.gov/Archives/edgar/data/320193/"
            "000032019323000106/aapl-20230930.htm"
        ),
    )


def test_discover_filings_uses_integer_cik_in_url() -> None:
    filings = discover_filings(
        company_for("AAPL"), _aapl_submissions(), archives_base_url=ARCHIVES
    )
    # The Archives path uses the integer CIK (no leading zeros), not "0000320193".
    assert all("/edgar/data/320193/" in f.primary_doc_url for f in filings)


def test_discover_filings_derives_fiscal_year_from_report_date() -> None:
    filings = discover_filings(
        company_for("AAPL"), _aapl_submissions(), archives_base_url=ARCHIVES
    )
    by_accn = {f.accession_number: f for f in filings}

    assert by_accn["0000320193-24-000123"].fiscal_year == 2024
    assert by_accn["0000320193-23-000106"].fiscal_year == 2023


def test_discover_filings_excludes_amendments() -> None:
    # A 10-K/A must NOT be treated as a 10-K — exact form match, not prefix.
    submissions = json.dumps(
        {
            "filings": {
                "recent": {
                    "accessionNumber": [
                        "0000000000-24-000001",
                        "0000000000-24-000002",
                    ],
                    "filingDate": ["2024-11-01", "2024-12-01"],
                    "reportDate": ["2024-09-28", "2024-09-28"],
                    "form": ["10-K", "10-K/A"],
                    "primaryDocument": ["a.htm", "b.htm"],
                }
            }
        }
    )

    filings = discover_filings(
        company_for("AAPL"), submissions, archives_base_url=ARCHIVES
    )

    assert [f.accession_number for f in filings] == ["0000000000-24-000001"]


def test_quarterly_amendment_on_overlapping_pages_is_recorded_once() -> None:
    from ingestion.submissions import ParsedAmendment

    root = json.loads(_aapl_submissions())
    recent = root["filings"]["recent"]
    recent["form"][0] = "10-Q/A"
    recent["reportDate"][0] = ""
    amendments: dict[str, ParsedAmendment] = {}
    for page in (root, recent):
        originals = discover_filings(
            company_for("AAPL"),
            json.dumps(page),
            archives_base_url=ARCHIVES,
            quarters={},
            amendments=amendments,
        )
        assert originals == []
    assert list(amendments) == ["0000320193-26-000013"]
    amended = next(iter(amendments.values()))
    assert amended.form_type == "10-Q/A"
    assert amended.period_end_date is None
