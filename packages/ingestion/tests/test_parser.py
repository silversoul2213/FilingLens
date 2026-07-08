"""Thin 10-K section parser — HTML → canonical Item sections.

Offline against a real AAPL FY2023 10-K excerpt (trimmed through Item 8; see
fixtures/README.md). Thin scope: assert the key retrieval sections are found, in
order, non-overlapping, that spans round-trip into the normalized filing text,
and that known content lands in the right section — not exhaustive accuracy.
"""

from __future__ import annotations

import functools
from pathlib import Path

import pytest

from ingestion.parser import (
    ParsedSection,
    _body_item_starts,
    normalize_filing_html,
    parse_sections,
)

FIXTURES = Path(__file__).parent / "fixtures"


@functools.lru_cache(maxsize=1)
def _fixture_html() -> str:
    return (FIXTURES / "aapl_10k_2023_excerpt.htm").read_text()


@functools.lru_cache(maxsize=1)
def _sections() -> tuple[ParsedSection, ...]:
    return tuple(parse_sections(_fixture_html()))


def test_parse_sections_finds_key_items_in_order() -> None:
    keys = [s.section_key for s in _sections()]
    for key in ("item_1", "item_1a", "item_7", "item_7a", "item_8"):
        assert key in keys
    # Canonical 10-K order: Business < Risk Factors < MD&A < Market Risk < Financials.
    assert (
        keys.index("item_1")
        < keys.index("item_1a")
        < keys.index("item_7")
        < keys.index("item_7a")
        < keys.index("item_8")
    )


def test_section_keys_are_unique_and_count_is_sane() -> None:
    # If the TOC weren't skipped, each item would appear twice (TOC one-liner +
    # body), so section_keys would collide — this catches that regression, and a
    # sane count rules out swallowing the whole doc into one section.
    keys = [s.section_key for s in _sections()]
    assert len(keys) == len(set(keys))
    assert 8 <= len(keys) <= 16  # a 10-K has ~a dozen items; not 1, not 30


def test_sections_are_contiguous_and_non_overlapping() -> None:
    sections = _sections()
    for earlier, later in zip(sections, sections[1:], strict=False):
        assert earlier.char_start < earlier.char_end  # non-empty span
        assert earlier.char_end == later.char_start  # contiguous, no overlap/gap


def test_section_spans_round_trip_into_normalized_text() -> None:
    # G-R8: char_start/char_end index into the filing's normalized text, and text
    # is exactly that slice — the origin Track B's Chunk offsets also use.
    normalized = normalize_filing_html(_fixture_html())
    for section in _sections():
        assert normalized[section.char_start : section.char_end] == section.text


def test_risk_factors_content_lands_in_item_1a() -> None:
    by_key = {s.section_key: s for s in _sections()}
    item_1a = by_key["item_1a"]
    assert item_1a.text.startswith("Item 1A. Risk Factors")
    assert "can be affected by a number of factors" in item_1a.text


def test_mdna_content_lands_in_item_7() -> None:
    by_key = {s.section_key: s for s in _sections()}
    item_7 = by_key["item_7"]
    assert "Management" in item_7.title
    assert "should be read in conjunction with the consolidated" in item_7.text


def test_parse_sections_raises_when_no_items_found() -> None:
    # G-R9: a 10-K that yields zero sections is an error, not a silent empty load.
    with pytest.raises(ValueError, match="no Item sections"):
        parse_sections("<html><body><p>Nothing itemized here.</p></body></html>")


def test_body_item_starts_skips_the_table_of_contents() -> None:
    # TOC lists 1,1A,8 ascending; body repeats from 1 — the ordinal reset marks
    # the body start, so the TOC run is dropped.
    matches = [(10, "1"), (20, "1A"), (30, "8"), (900, "1"), (950, "1A"), (999, "8")]
    assert _body_item_starts(matches) == [(900, "1"), (950, "1A"), (999, "8")]


def test_body_item_starts_without_toc_keeps_all_matches() -> None:
    # A filing with no TOC (single ascending run) — every header is a body header.
    matches = [(0, "1"), (100, "1A"), (200, "7")]
    assert _body_item_starts(matches) == matches
