"""Citation parse/validate: repair-or-drop against the context's tag index.

The load-bearing property: the parser can NEVER emit a citation that the
context did not offer. Repair is limited to whitespace removal and lowercasing;
identifiers are never fuzzy-matched. Claims without a surviving citation are
dropped; zero surviving claims means abstention.
"""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from agents.citations import resolve_answer
from agents.context import build_context, citation_tag
from common.retrieval_types import Chunk, RetrievedChunk

AAPL_TAG = "0000320193-23-000106:item_7:3"
NVDA_TAG = "0001045810-26-000021:item_15:12"


def _context(reranked_chunks: list[RetrievedChunk]) -> dict[str, RetrievedChunk]:
    return dict(build_context(reranked_chunks, max_chunks=8).by_tag)


def test_valid_tag_resolves_to_the_context_chunk(
    reranked_chunks: list[RetrievedChunk],
) -> None:
    by_tag = _context(reranked_chunks)
    cited = reranked_chunks[0].chunk

    result = resolve_answer(f"Net sales were $383,285 million. [{AAPL_TAG}]", by_tag)

    assert result.status == "answered"
    assert len(result.claims) == 1
    assert result.claims[0].citation_indexes == (0,)
    citation = result.citations[0]
    assert citation.chunk_id == cited.chunk_id
    assert citation.filing_accession == cited.filing_accession
    assert citation.section_key == cited.section_key
    assert citation.chunk_index == cited.chunk_index
    assert citation.quote == cited.text
    assert (citation.char_start, citation.char_end) == (
        cited.char_start,
        cited.char_end,
    )


def test_uncited_trailing_text_is_dropped_from_claims(
    reranked_chunks: list[RetrievedChunk],
) -> None:
    by_tag = _context(reranked_chunks)

    result = resolve_answer(
        f"Net sales were $383,285 million. [{AAPL_TAG}] "
        "Let me know if you need anything else.",
        by_tag,
    )

    assert result.status == "answered"
    assert len(result.claims) == 1
    assert result.answer is not None
    assert "Let me know" not in result.answer


def test_unterminated_bracket_is_not_parsed_as_a_citation(
    reranked_chunks: list[RetrievedChunk],
) -> None:
    by_tag = _context(reranked_chunks)

    result = resolve_answer(f"Net sales rose. [{AAPL_TAG}", by_tag)

    assert result.status == "abstained"
    assert result.abstain_reason == "no_supported_claims"
    assert result.citations == ()


def test_tag_with_unknown_accession_is_dropped_never_repaired(
    reranked_chunks: list[RetrievedChunk],
) -> None:
    by_tag = _context(reranked_chunks)
    near_miss = "[0000320193-23-000107:item_7:3]"  # one digit off — must NOT match

    result = resolve_answer(f"Net sales were $383,285 million. {near_miss}", by_tag)

    assert result.status == "abstained"
    assert result.abstain_reason == "no_supported_claims"


def test_tag_whitespace_is_repaired(
    reranked_chunks: list[RetrievedChunk],
) -> None:
    by_tag = _context(reranked_chunks)

    result = resolve_answer(
        "Net sales were $383,285 million. [ 0000320193-23-000106 : item_7 : 3 ]",
        by_tag,
    )

    assert result.status == "answered"
    assert result.citations[0].chunk_id == "0000320193-23-000106:item_7:3"


def test_tag_section_key_case_is_repaired_to_canonical_lowercase(
    reranked_chunks: list[RetrievedChunk],
) -> None:
    by_tag = _context(reranked_chunks)

    result = resolve_answer(
        "Net sales were $383,285 million. [0000320193-23-000106:ITEM_7:3]", by_tag
    )

    assert result.status == "answered"
    assert result.citations[0].section_key == "item_7"


def test_duplicate_tags_yield_one_citation_referenced_by_both_claims(
    reranked_chunks: list[RetrievedChunk],
) -> None:
    by_tag = _context(reranked_chunks)

    result = resolve_answer(
        f"Net sales were $383,285 million. [{AAPL_TAG}] "
        f"That was up two percent. [{AAPL_TAG}]",
        by_tag,
    )

    assert result.status == "answered"
    assert len(result.citations) == 1
    assert len(result.claims) == 2
    assert all(claim.citation_indexes == (0,) for claim in result.claims)


def test_claim_keeps_valid_tag_and_drops_the_invalid_one(
    reranked_chunks: list[RetrievedChunk],
) -> None:
    by_tag = _context(reranked_chunks)

    result = resolve_answer(
        f"Both filings report revenue. [{AAPL_TAG}] [9999999999-99-999999:item_8:0]",
        by_tag,
    )

    assert result.status == "answered"
    assert len(result.claims) == 1
    assert [c.chunk_id for c in result.citations] == [AAPL_TAG]


def test_all_claims_dropped_abstains_with_no_supported_claims(
    reranked_chunks: list[RetrievedChunk],
) -> None:
    by_tag = _context(reranked_chunks)

    result = resolve_answer(
        "Revenue was strong. [9999999999-99-999999:item_8:0] Growth continued.",
        by_tag,
    )

    assert result.status == "abstained"
    assert result.abstain_reason == "no_supported_claims"
    assert result.answer is None
    assert result.claims == ()


def test_sentinel_reply_abstains_with_insufficient_evidence(
    reranked_chunks: list[RetrievedChunk],
) -> None:
    by_tag = _context(reranked_chunks)

    result = resolve_answer("  INSUFFICIENT_EVIDENCE.\n", by_tag)

    assert result.status == "abstained"
    assert result.abstain_reason == "insufficient_evidence"


def test_answer_recomposed_from_surviving_claims_without_tags(
    reranked_chunks: list[RetrievedChunk],
) -> None:
    by_tag = _context(reranked_chunks)

    result = resolve_answer(
        f"Apple's net sales were $383,285 million. [{AAPL_TAG}] "
        f"NVIDIA's revenue was $215,938 million. [{NVDA_TAG}] "
        "Hope this helps!",
        by_tag,
    )

    assert result.status == "answered"
    assert result.answer == (
        "Apple's net sales were $383,285 million. "
        "NVIDIA's revenue was $215,938 million."
    )
    assert len(result.citations) == 2


# --- properties ---------------------------------------------------------------
# Hypothesis tests cannot take pytest fixtures, so the property context is built
# module-level from the same frozen dataclasses.


def _property_chunk(accession: str, section_key: str, index: int) -> RetrievedChunk:
    text = f"Fixture text for {accession} {section_key} #{index}."
    return RetrievedChunk(
        chunk=Chunk(
            chunk_id=f"{accession}:{section_key}:{index}",
            filing_accession=accession,
            ticker="AAPL" if accession.startswith("0000320193") else "NVDA",
            cik="0000320193",
            form_type="10-K",
            fiscal_year=2023,
            section_key=section_key,
            chunk_index=index,
            text=text,
            char_start=0,
            char_end=len(text),
            token_count=len(text.split()),
        ),
        score=1.0,
    )


_PROPERTY_CONTEXT = dict(
    build_context(
        [
            _property_chunk("0000320193-23-000106", "item_7", 3),
            _property_chunk("0001045810-26-000021", "item_15", 12),
        ],
        max_chunks=8,
    ).by_tag
)

_RAW_TEXT = st.text(
    alphabet=st.characters(min_codepoint=32, max_codepoint=126),
    max_size=300,
)
_INJECTED = st.lists(
    st.sampled_from(
        [
            f"[{AAPL_TAG}]",
            f"[{NVDA_TAG}]",
            f"[{AAPL_TAG.upper()}]",
            "[0000320193-23-000106:item_7:99]",  # invented chunk_index
            "[not-a-tag]",
            "[[]]",
        ]
    ),
    max_size=4,
)


@settings(max_examples=200, derandomize=True)
@given(raw=_RAW_TEXT, injected=_INJECTED)
def test_parser_never_emits_a_citation_absent_from_context(
    raw: str, injected: list[str]
) -> None:
    text = raw + " ".join(injected)

    result = resolve_answer(text, _PROPERTY_CONTEXT)

    context_ids = {rc.chunk.chunk_id for rc in _PROPERTY_CONTEXT.values()}
    assert {c.chunk_id for c in result.citations} <= context_ids
    for claim in result.claims:
        assert claim.citation_indexes
        assert all(0 <= i < len(result.citations) for i in claim.citation_indexes)


@settings(max_examples=200, derandomize=True)
@given(raw=_RAW_TEXT)
def test_parser_is_total_on_arbitrary_model_text(raw: str) -> None:
    result = resolve_answer(raw, _PROPERTY_CONTEXT)

    assert result.status in ("answered", "abstained")
    if result.status == "answered":
        assert result.claims
    else:
        assert result.claims == () and result.citations == ()


def test_uppercase_section_key_in_source_chunk_still_resolves() -> None:
    # The validation index must be keyed on the same normalized form the parser
    # repairs model tags into — otherwise a source chunk with an uppercase
    # section key would silently drop every valid citation for it.
    upper = _property_chunk("0000320193-23-000106", "ITEM_8", 0)
    by_tag = dict(build_context([upper], max_chunks=8).by_tag)
    tag = citation_tag(upper.chunk)

    result = resolve_answer(f"Revenue was $1,000 million. [{tag}]", by_tag)

    assert result.status == "answered"
    assert result.citations[0].section_key == "ITEM_8"  # source-faithful payload
