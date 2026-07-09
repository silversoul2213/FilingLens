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
    _ORDINAL,
    ParsedSection,
    _body_item_starts,
    _validate_sections,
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


@functools.lru_cache(maxsize=1)
def _nvda_html() -> str:
    return (FIXTURES / "nvda_10k_2026.htm").read_text()


@functools.lru_cache(maxsize=1)
def _nvda_sections() -> tuple[ParsedSection, ...]:
    return tuple(parse_sections(_nvda_html()))


def _ordinal(section_key: str) -> float:
    return _ORDINAL[section_key.removeprefix("item_").upper()]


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


# --- NVDA fiscal-2026 10-K: the parser must recover the full body -------------
# NVDA's HTML fooled the naive `Item N.` regex: mid-sentence cross-references and
# a repeated Risk-Factors summary header spawned duplicate, non-monotonic keys,
# so `persist_sections` (ON CONFLICT DO NOTHING) kept the first stub of each key
# and silently dropped the real 100k+ blocks. These specify the fixed behavior on
# the full committed fixture; they FAIL on the pre-fix parser (dup keys, item_7 /
# item_15 stubs) and must not perturb the AAPL tests above.


def test_nvda_section_keys_are_unique() -> None:
    keys = [s.section_key for s in _nvda_sections()]
    assert len(keys) == len(set(keys)), f"duplicate section keys: {keys}"


def test_nvda_sections_are_monotonic_and_contiguous() -> None:
    sections = _nvda_sections()
    ordinals = [_ordinal(s.section_key) for s in sections]
    assert ordinals == sorted(set(ordinals))  # strictly increasing, no repeats
    for earlier, later in zip(sections, sections[1:], strict=False):
        assert earlier.char_start < earlier.char_end  # non-empty span
        assert earlier.char_end == later.char_start  # contiguous, no overlap/gap


def test_nvda_captures_the_full_body_nothing_dropped() -> None:
    # Acceptance gate: the parser's own extraction covers the whole body (~330k),
    # so once keys are unique nothing is dropped at persistence. Compare to the
    # parser's OWN normalized text, not a peer-relative number.
    normalized = normalize_filing_html(_nvda_html())
    sections = _nvda_sections()
    captured = sum(s.char_end - s.char_start for s in sections)
    assert len(sections) == 22
    assert captured == len(normalized) - sections[0].char_start
    assert captured > 300_000  # a real 10-K body, not ~70k of stubs


def test_nvda_mdna_lands_in_item_7() -> None:
    item_7 = {s.section_key: s for s in _nvda_sections()}["item_7"]
    assert "Management" in item_7.title
    assert len(item_7.text) > 20_000  # the real MD&A, not a 221-char stub


def test_nvda_financial_statements_land_in_item_15() -> None:
    # NVDA presents its financial statements under Part IV Item 15 (its Item 8 is
    # a cross-reference pointer); the parser must capture them faithfully there.
    item_15 = {s.section_key: s for s in _nvda_sections()}["item_15"]
    assert "Consolidated Balance Sheets" in item_15.text
    assert "Report of Independent Registered" in item_15.text
    assert len(item_15.text) > 50_000


def test_nvda_item_8_is_the_cross_reference_pointer() -> None:
    item_8 = {s.section_key: s for s in _nvda_sections()}["item_8"]
    assert "Financial Statements and Supplementary Data" in item_8.text
    assert len(item_8.text) < 1_000  # a pointer, not the statements themselves


def test_mid_sentence_item_header_does_not_start_a_section() -> None:
    # Only a header that STARTS its line is a section boundary; the same "Item 1A."
    # string mid-sentence (a cross-reference) must not spawn a duplicate section.
    html = (
        "<html><body>"
        "<p>Item 1. Business</p><p>We design GPUs.</p>"
        "<p>Item 1A. Risk Factors</p>"
        "<p>Our results can vary. As discussed in Item 1A. Risk Factors, "
        "supply is a concern.</p>"
        "<p>Item 7. Management's Discussion and Analysis</p><p>Revenue grew.</p>"
        "</body></html>"
    )
    keys = [s.section_key for s in parse_sections(html)]
    assert keys == ["item_1", "item_1a", "item_7"]


# --- post-parse invariant (fail-closed safety net) ----------------------------


def _span(key: str, start: int, end: int) -> ParsedSection:
    return ParsedSection(key, "title", start, end, "x" * (end - start))


def test_validate_sections_rejects_duplicate_keys() -> None:
    with pytest.raises(ValueError, match="duplicate section keys"):
        _validate_sections([_span("item_7", 0, 10), _span("item_7", 10, 20)])


def test_validate_sections_rejects_non_monotonic_ordinals() -> None:
    with pytest.raises(ValueError, match="non-monotonic"):
        _validate_sections([_span("item_7", 0, 10), _span("item_3", 10, 20)])


def test_validate_sections_rejects_gaps_or_overlap() -> None:
    with pytest.raises(ValueError, match="contiguous"):
        _validate_sections([_span("item_1", 0, 10), _span("item_2", 12, 20)])
