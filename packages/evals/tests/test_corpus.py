"""Corpus accession fetch — read-only SELECT against the filings table.

Integration-marked: needs Postgres (skips when unreachable). Asserts shape
only (dashed accession format, non-empty) — never fact values, and no real
accession is hard-coded here.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from common.config import Settings
from evals.cli import main
from evals.corpus import fetch_corpus_accessions

ACCESSION_RE = re.compile(r"\d{10}-\d{2}-\d{6}")


@pytest.mark.integration
class TestFetchCorpusAccessions:
    async def test_returns_dashed_unique_accessions(self, require_db: None) -> None:
        accessions = await fetch_corpus_accessions(Settings().database_url)

        assert isinstance(accessions, frozenset)
        assert len(accessions) > 0
        assert all(ACCESSION_RE.fullmatch(a) for a in accessions)


@pytest.mark.integration
class TestValidateCheckCorpus:
    def test_unknown_accession_rejected_via_cli(
        self,
        require_db: None,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        item: dict[str, Any] = {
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
        }
        golden = tmp_path / "golden.jsonl"
        golden.write_text(json.dumps(item) + "\n")

        exit_code = main(["validate", str(golden), "--check-corpus"])

        assert exit_code == 1
        assert "not a filing in the corpus" in capsys.readouterr().err
