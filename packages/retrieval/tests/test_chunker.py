"""Section-aware chunker: offsets, token budget, coverage, determinism.

The chunker turns a section's normalized text into ``Chunk``s. The invariants
that make citation possible: a chunk's ``text`` is *exactly* the slice its
offsets name, every token lands in some chunk, and the same input always
produces the same chunks. Property tests (hypothesis) pin the invariants;
known-answer tests pin the exact windowing (boundaries derived by hand, never
copied from the implementation).
"""

from __future__ import annotations

from itertools import pairwise

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from common.retrieval_types import Chunk
from retrieval.chunker import chunk_section, whitespace_token_spans

# ASCII printable incl. space, so tokens and whitespace both occur.
TEXT = st.text(st.characters(min_codepoint=32, max_codepoint=126), max_size=200)


def _chunk(
    text: str, *, max_tokens: int = 350, overlap_tokens: int = 50
) -> list[Chunk]:
    return chunk_section(
        text=text,
        filing_accession="0000320193-23-000106",
        ticker="AAPL",
        cik="0000320193",
        form_type="10-K",
        fiscal_year=2023,
        section_key="item_7",
        max_tokens=max_tokens,
        overlap_tokens=overlap_tokens,
    )


# --- property tests -------------------------------------------------------


@settings(deadline=None)
@given(text=TEXT)
def test_chunk_text_equals_its_own_offsets(text: str) -> None:
    for c in _chunk(text, max_tokens=8, overlap_tokens=2):
        assert text[c.char_start : c.char_end] == c.text


@settings(deadline=None)
@given(text=TEXT)
def test_token_count_matches_tokenizer_and_respects_budget(text: str) -> None:
    max_tokens = 8
    for c in _chunk(text, max_tokens=max_tokens, overlap_tokens=2):
        # Re-tokenize the chunk's own text independently of the chunker.
        assert c.token_count == len(whitespace_token_spans(c.text))
        assert 1 <= c.token_count <= max_tokens


@settings(deadline=None)
@given(text=TEXT)
def test_indices_sequential_and_offsets_strictly_increasing(text: str) -> None:
    chunks = _chunk(text, max_tokens=8, overlap_tokens=2)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    starts = [c.char_start for c in chunks]
    assert starts == sorted(starts)
    assert len(set(starts)) == len(starts)  # strictly increasing, no repeats


@settings(deadline=None)
@given(text=TEXT)
def test_every_token_is_covered_with_no_gaps(text: str) -> None:
    spans = whitespace_token_spans(text)
    chunks = _chunk(text, max_tokens=8, overlap_tokens=2)
    if not spans:
        assert chunks == []
        return
    assert chunks[0].char_start == spans[0][0]
    assert chunks[-1].char_end == spans[-1][1]
    for prev, cur in pairwise(chunks):
        assert cur.char_start <= prev.char_end  # contiguous or overlapping


@settings(deadline=None)
@given(text=TEXT)
def test_metadata_is_propagated_to_every_chunk(text: str) -> None:
    for c in _chunk(text, max_tokens=8, overlap_tokens=2):
        assert c.filing_accession == "0000320193-23-000106"
        assert c.ticker == "AAPL"
        assert c.cik == "0000320193"
        assert c.form_type == "10-K"
        assert c.fiscal_year == 2023
        assert c.section_key == "item_7"


@settings(deadline=None)
@given(text=TEXT)
def test_chunking_is_deterministic(text: str) -> None:
    assert _chunk(text, max_tokens=8, overlap_tokens=2) == _chunk(
        text, max_tokens=8, overlap_tokens=2
    )


# --- known-answer tests (boundaries derived by hand) ----------------------


def test_empty_or_whitespace_text_yields_no_chunks() -> None:
    assert _chunk("") == []
    assert _chunk("   \n\t ") == []


def test_short_section_is_a_single_stripped_chunk() -> None:
    # "  hello world  ": tokens hello[2,7], world[8,13].
    chunks = _chunk("  hello world  ", max_tokens=8, overlap_tokens=2)
    assert len(chunks) == 1
    c = chunks[0]
    assert (c.text, c.char_start, c.char_end, c.token_count) == (
        "hello world",
        2,
        13,
        2,
    )
    assert c.chunk_index == 0


def test_known_windowing_without_overlap() -> None:
    # "a b c d e": tokens at 0,2,4,6,8. max_tokens=2, overlap=0 -> step 2.
    chunks = _chunk("a b c d e", max_tokens=2, overlap_tokens=0)
    assert [(c.text, c.char_start, c.char_end, c.token_count) for c in chunks] == [
        ("a b", 0, 3, 2),
        ("c d", 4, 7, 2),
        ("e", 8, 9, 1),
    ]


def test_known_windowing_with_overlap() -> None:
    # max_tokens=3, overlap=1 -> step 2 -> windows tokens[0:3], tokens[2:5].
    chunks = _chunk("a b c d e", max_tokens=3, overlap_tokens=1)
    assert [(c.text, c.char_start, c.char_end, c.token_count) for c in chunks] == [
        ("a b c", 0, 5, 3),
        ("c d e", 4, 9, 3),
    ]


def test_invalid_params_raise() -> None:
    with pytest.raises(ValueError):
        _chunk("a b c", max_tokens=2, overlap_tokens=2)  # overlap == max
    with pytest.raises(ValueError):
        _chunk("a b c", max_tokens=0, overlap_tokens=0)  # non-positive budget
