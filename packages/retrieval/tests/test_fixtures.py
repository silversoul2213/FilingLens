"""The fixture chunk corpus must honor the frozen §5 ``Chunk`` contract.

These guards keep the hand-authored corpus auditable and aligned with what Track
A's real chunker emits at merge (``CONTRACT_DAY1.md`` §5): if a field drifts,
they fail before any ranking test builds on bad data.
"""

from __future__ import annotations

import re
from collections import defaultdict

from common.retrieval_types import Chunk

ACCESSION_RE = re.compile(r"^\d{10}-\d{2}-\d{6}$")
SECTION_KEY_RE = re.compile(r"^item_[0-9]+[a-z]?$")
VALID_FORM_TYPES = {"10-K", "10-Q"}


def test_corpus_size_is_in_contract_range(chunks: list[Chunk]) -> None:
    # §5 asks for ~15–20 hand-authored chunks; allow a little headroom.
    assert 15 <= len(chunks) <= 30


def test_chunk_ids_are_unique(chunks: list[Chunk]) -> None:
    ids = [c.chunk_id for c in chunks]
    assert len(set(ids)) == len(ids)


def test_all_rows_have_correct_field_types(chunks: list[Chunk]) -> None:
    for c in chunks:
        assert isinstance(c, Chunk)
        assert isinstance(c.chunk_id, str) and c.chunk_id
        assert isinstance(c.filing_accession, str)
        assert isinstance(c.ticker, str) and c.ticker
        assert isinstance(c.cik, str)
        assert isinstance(c.form_type, str)
        assert isinstance(c.fiscal_year, int) and not isinstance(c.fiscal_year, bool)
        assert isinstance(c.section_key, str)
        assert isinstance(c.chunk_index, int)
        assert isinstance(c.text, str)
        assert isinstance(c.char_start, int)
        assert isinstance(c.char_end, int)
        assert isinstance(c.token_count, int)


def test_identifiers_match_sec_formats(chunks: list[Chunk]) -> None:
    for c in chunks:
        assert ACCESSION_RE.match(c.filing_accession), c.filing_accession
        assert c.cik.isdigit(), c.cik
        assert c.form_type in VALID_FORM_TYPES, c.form_type
        assert SECTION_KEY_RE.match(c.section_key), c.section_key
        assert 1994 <= c.fiscal_year <= 2100, c.fiscal_year


def test_spans_are_internally_consistent(chunks: list[Chunk]) -> None:
    # char_end - char_start must equal the chunk's own text length, so the
    # offsets are coherent indices into the section's normalized text.
    for c in chunks:
        assert c.text != ""
        assert c.char_start >= 0
        assert c.char_end > c.char_start
        assert c.char_end - c.char_start == len(c.text), c.chunk_id
        assert c.token_count > 0


def test_corpus_covers_multiple_companies_forms_and_a_fiscal_offset_company(
    chunks: list[Chunk],
) -> None:
    tickers = {c.ticker for c in chunks}
    forms = {c.form_type for c in chunks}
    assert len(tickers) >= 3
    assert forms == VALID_FORM_TYPES  # both 10-K and 10-Q present
    # NVDA's fiscal year ends late January — the documented fiscal≠calendar case
    # the financial-data test-hygiene rule requires.
    assert "NVDA" in tickers


def test_at_least_one_section_has_multiple_ordered_chunks(chunks: list[Chunk]) -> None:
    groups: defaultdict[tuple[str, str], list[Chunk]] = defaultdict(list)
    for c in chunks:
        groups[(c.filing_accession, c.section_key)].append(c)

    multi = [g for g in groups.values() if len(g) >= 2]
    assert multi, "need >=1 section with >=2 chunks for ordering tests"
    for g in multi:
        ordered = sorted(g, key=lambda c: c.chunk_index)
        # chunk_index is sequential from 0 within a section...
        assert [c.chunk_index for c in ordered] == list(range(len(ordered)))
        # ...and char offsets are non-decreasing with chunk_index.
        starts = [c.char_start for c in ordered]
        assert starts == sorted(starts)
