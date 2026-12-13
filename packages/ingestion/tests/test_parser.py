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
from hypothesis import given
from hypothesis import strategies as st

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
    assert sections[-1].char_end == len(normalized)  # the cover extends to EOF
    assert sections[0].char_start < len(normalized) * 0.15  # body starts early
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


def test_reprinted_header_collapses_to_the_real_section_start() -> None:
    # A "Risk Factors Summary" that reprints the Item 1A header before the real
    # section: keep-LAST must anchor item_1a at the real block (keep-first would
    # anchor it at the summary), and the preamble is absorbed into item_1.
    html = (
        "<html><body>"
        "<p>Item 1. Business</p><p>Item 1A. Risk Factors</p><p>Item 7. MDA</p>"
        "<p>Item 1. Business</p><p>We design GPUs.</p>"
        "<p>Item 1A. Risk Factors</p><p>Summary of principal risks.</p>"
        "<p>Item 1A. Risk Factors</p><p>The real block: competition, supply.</p>"
        "<p>Item 7. Management Discussion</p><p>Revenue grew.</p>"
        "</body></html>"
    )
    by_key = {s.section_key: s for s in parse_sections(html)}
    assert "The real block" in by_key["item_1a"].text
    assert "Summary of principal risks" not in by_key["item_1a"].text
    assert "Summary of principal risks" in by_key["item_1"].text  # absorbed


def test_stray_late_cross_reference_fails_closed() -> None:
    # WIRING: a stray line-start reprint of an earlier item late in the body
    # survives the line-start filter and keep-last dedup and yields a
    # non-monotonic cover — parse_sections itself must raise, never return a
    # silently mangled sectioning (deleting the validator call must fail this).
    html = (
        "<html><body>"
        "<p>Item 1. Business</p><p>Item 1A. Risk Factors</p>"
        "<p>Item 7. MDA</p><p>Item 8. Financials</p>"
        "<p>Item 1. Business</p><p>GPUs.</p>"
        "<p>Item 1A. Risk Factors</p><p>Risks.</p>"
        "<p>Item 7. Management Discussion</p><p>Revenue grew.</p>"
        "<p>Item 1A. Risk Factors</p>"
        "<p>Item 8. Financial Statements</p><p>Tables.</p>"
        "</body></html>"
    )
    with pytest.raises(ValueError, match="non-monotonic"):
        parse_sections(html)


def test_misidentified_body_start_fails_closed() -> None:
    # With NO TOC, a hyperlinked cross-reference (line-start after normalization)
    # whose ordinal drops below its predecessor would make the TOC-reset
    # heuristic treat Items 1-7 as "the TOC" and silently discard them. The
    # validator must refuse a body that does not start at Item 1.
    html = (
        "<html><body>"
        "<p>Item 1. Business</p><p>We design GPUs.</p>"
        "<p>Item 1A. Risk Factors</p><p>Real risk body.</p>"
        "<p>Item 7. Management Discussion</p>"
        '<p>Revenue grew. See <a href="#s">Item 1A. Risk Factors</a> above.</p>'
        "<p>Item 8. Financial Statements</p><p>Tables.</p>"
        "</body></html>"
    )
    with pytest.raises(ValueError, match="does not start at Item 1"):
        parse_sections(html)


# --- post-parse invariant (fail-closed safety net) ----------------------------


def _span(key: str, start: int, end: int) -> ParsedSection:
    return ParsedSection(key, "title", start, end, "x" * (end - start))


def test_validate_sections_rejects_duplicate_keys() -> None:
    with pytest.raises(ValueError, match="duplicate section keys"):
        _validate_sections([_span("item_1", 0, 10), _span("item_1", 10, 20)])


def test_validate_sections_rejects_body_not_starting_at_item_1() -> None:
    with pytest.raises(ValueError, match="does not start at Item 1"):
        _validate_sections([_span("item_1a", 0, 10), _span("item_2", 10, 20)])


def test_validate_sections_rejects_non_monotonic_ordinals() -> None:
    with pytest.raises(ValueError, match="non-monotonic"):
        _validate_sections(
            [_span("item_1", 0, 10), _span("item_7", 10, 20), _span("item_3", 20, 30)]
        )


def test_validate_sections_rejects_gaps_or_overlap() -> None:
    with pytest.raises(ValueError, match="contiguous"):
        _validate_sections([_span("item_1", 0, 10), _span("item_2", 12, 20)])


def test_quarter_repeated_print_headers_keep_microsoft_body() -> None:
    import gzip

    html = gzip.decompress((FIXTURES / "msft_10q_2026_q3.htm.gz").read_bytes()).decode()
    parsed = parse_sections(html, form_type="10-Q")
    sections = {section.section_key: section for section in parsed}
    assert list(sections) == [
        "part_i_item_1",
        "part_i_item_2",
        "part_i_item_3",
        "part_i_item_4",
        "part_ii_item_1",
        "part_ii_item_1a",
        "part_ii_item_2",
        "part_ii_item_5",
        "part_ii_item_6",
    ]
    assert "Fair Value Measurements" in sections["part_i_item_1"].text
    assert "Refer to" in sections["part_ii_item_1"].text


def test_annual_headings_accept_colons_dashes_and_indentation() -> None:
    html = (
        "<p>ITEM 1: Business</p><p>ITEM 1A: Risk Factors</p>"
        "<p> ITEM 1 - BUSINESS</p><p>Company overview.</p>"
        "<p> ITEM 1A - RISK FACTORS</p><p>Risk discussion.</p>"
    )
    body = parse_sections(html)
    assert [s.section_key for s in body] == ["item_1", "item_1a"]
    assert "Company overview." in body[0].text


def test_annual_cross_reference_with_report_suffix_stays_inside_risk_section() -> None:
    html = (
        "<p>Item 1. Business</p><p>Our products.</p>"
        "<p>Item 1A. Risk Factors</p>"
        '<p>See <a href="#business">Item 1. Business</a> of this report.</p>'
    )
    body = parse_sections(html)
    assert [s.section_key for s in body] == ["item_1", "item_1a"]
    assert "of this report." in body[1].text


def test_quarter_headings_handle_zero_width_separators_and_controls_title() -> None:
    html = (
        "<p>Part I - Financial Information</p><p>\u200b</p>"
        "<p>Item 1 - Financial Statements</p><p>Revenue and expenses.</p>"
        "<p>Item 9A. Controls and Procedures</p><p>Controls narrative.</p>"
        "<p>Part II - Other Information</p><p>Item 1: Legal Proceedings</p>"
        "<p>Disputes.</p>"
    )
    body = parse_sections(html, form_type="10-Q")
    assert [s.section_key for s in body] == [
        "part_i_item_1",
        "part_i_item_4",
        "part_ii_item_1",
    ]
    assert "Controls narrative." in body[1].text


def test_contents_links_resolve_ambiguous_annual_body() -> None:
    html = (
        '<table><tr><td><a href="#business">Item 1. Business</a></td></tr>'
        '<tr><td><a href="#risks">Item 1A. Risk Factors</a></td></tr>'
        '<tr><td><a href="#financials">Item 8. Financial Statements</a></td></tr>'
        "</table>"
        '<p id="business">Item 1. Business</p><p>Company description.</p>'
        '<p id="risks">Item 1A. Risk Factors</p><p>Risk discussion.</p>'
        "<p>Item 1. Business</p><p>Additional reference.</p>"
        '<p id="financials">Item 8. Financial Statements</p><p>Financial tables.</p>'
    )
    sections = parse_sections(html)
    assert [section.section_key for section in sections] == [
        "item_1",
        "item_1a",
        "item_8",
    ]
    assert "Company description." in sections[0].text
    assert "Additional reference." in sections[1].text
    text = normalize_filing_html(html)
    assert all(text[s.char_start : s.char_end] == s.text for s in sections)


@pytest.mark.parametrize(
    ("accession", "source", "form_type"),
    [
        ("0000858877-23-000023", "csco_10k_2023.htm.gz", "10-K"),
        ("0000320193-26-000013", "aapl_10q_2026_q2.htm.gz", "10-Q"),
        ("0001193125-26-191507", "msft_10q_2026_q3.htm.gz", "10-Q"),
    ],
)
def test_real_filing_boundaries_match_contents_references(
    accession: str, source: str, form_type: str
) -> None:
    import gzip
    import json
    from hashlib import sha256

    references = [
        json.loads(line)
        for line in (FIXTURES / "phase1" / "sections.jsonl").read_text().splitlines()
    ]
    raw = gzip.decompress((FIXTURES / source).read_bytes()).decode()
    sections = {s.section_key: s for s in parse_sections(raw, form_type=form_type)}
    selected = [row for row in references if row["accession"] == accession]
    assert len(selected) == 6
    for ref in selected:
        section = sections[ref["key"]]
        assert (section.char_start, section.char_end) == (ref["start"], ref["end"])
        assert sha256(section.text.encode()).hexdigest() == ref["sha256"]


@given(
    quarterly=st.booleans(),
    bodies=st.lists(
        st.text(alphabet="abc XYZ .01234", min_size=1, max_size=40),
        min_size=3,
        max_size=3,
    ),
)
def test_section_spans_remain_ordered_and_round_trip(
    quarterly: bool, bodies: list[str]
) -> None:
    if quarterly:
        titles = [
            "<p>Part I</p><p>Item 1. Financial Statements</p>",
            "<p>Item 2. Management Discussion</p>",
            "<p>Part II</p><p>Item 1. Legal Proceedings</p>",
        ]
        keys = ["part_i_item_1", "part_i_item_2", "part_ii_item_1"]
    else:
        titles = [
            "<p>Item 1. Business</p>",
            "<p>Item 1A. Risk Factors</p>",
            "<p>Item 7. Management Discussion</p>",
        ]
        keys = ["item_1", "item_1a", "item_7"]
    html = "".join(
        f"{title}<p>{body}</p>" for title, body in zip(titles, bodies, strict=True)
    )
    sections = parse_sections(html, form_type="10-Q" if quarterly else "10-K")
    source = normalize_filing_html(html)
    assert [section.section_key for section in sections] == keys
    previous_end = 0
    for section in sections:
        assert previous_end <= section.char_start < section.char_end <= len(source)
        assert section.text == source[section.char_start : section.char_end]
        previous_end = section.char_end


def test_report_reference_with_detached_punctuation_stays_in_body() -> None:
    html = (
        "<p>Item 1. Business</p><p>Company description.</p>"
        "<p>Item 1A. Risk Factors</p><p>Risk discussion.</p>"
        "<p>Item 1C. Cybersecurity</p>"
        '<p>See <a href="#risks">Item 1A: Risk Factors</a>.</p>'
        "<p>Item 2. Properties</p><p>Locations.</p>"
    )
    sections = parse_sections(html)
    assert [s.section_key for s in sections] == [
        "item_1",
        "item_1a",
        "item_1c",
        "item_2",
    ]
    assert "Risk discussion." in sections[1].text
    assert "Item 1A: Risk Factors" in sections[2].text
