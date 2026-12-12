"""Citation parsing and validation: repair-or-drop against the context index.

The model's reply is split into tag-terminated segments: each maximal text run
followed by one or more ``[tag]`` groups is a claim, cited by those tags. A tag
is *repaired* only by whitespace removal and lowercasing; anything that then
fails an exact lookup in the context's ``by_tag`` index is dropped — identifiers
are never fuzzy-matched, so the parser cannot emit a citation the context did
not offer. Claims left with no valid citation are dropped; zero surviving
claims (or the sentinel) means abstention.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from agents.answer_types import AbstainReason, AnswerResult, Citation, Claim
from agents.context import normalize_tag
from common.retrieval_types import RetrievedChunk

_TAG_RE = re.compile(r"\[\s*([^\[\]]+?)\s*\]")
_SENTINEL = "INSUFFICIENT_EVIDENCE"


def _abstained(reason: AbstainReason) -> AnswerResult:
    return AnswerResult(
        status="abstained",
        answer=None,
        claims=(),
        citations=(),
        abstain_reason=reason,
    )


def _is_sentinel(raw: str) -> bool:
    return raw.strip().rstrip(".").strip() == _SENTINEL


def _segments(
    raw: str, *, require_complete: bool
) -> list[tuple[str, list[str]]] | None:
    """Split raw model text into (claim_text, tag_group) segments.

    Consecutive tags (whitespace-only gaps) attach to the same preceding text
    run. Tags with no preceding text and text with no following tag are both
    discarded — uncited text is never returned as a claim.
    """
    segments: list[tuple[str, list[str]]] = []
    pending_text = ""
    pos = 0
    for match in _TAG_RE.finditer(raw):
        pending_text += raw[pos : match.start()]
        pos = match.end()
        tag = normalize_tag(match.group(1))
        if pending_text.strip():
            segments.append((pending_text.strip(), [tag]))
        elif segments and not pending_text.strip():
            segments[-1][1].append(tag)
        elif require_complete:
            return None
        pending_text = ""
    if require_complete and raw[pos:].strip():
        return None
    return segments


def resolve_answer(
    raw: str,
    by_tag: Mapping[str, RetrievedChunk],
    *,
    require_complete: bool = False,
) -> AnswerResult:
    """Validate a model reply against the context and build the final answer."""
    if _is_sentinel(raw):
        return _abstained("insufficient_evidence")

    citations: list[Citation] = []
    citation_index: dict[str, int] = {}
    claims: list[Claim] = []

    segments = _segments(raw, require_complete=require_complete)
    if segments is None:
        return _abstained("verification_failed")
    for text, tags in segments:
        valid: list[int] = []
        seen: set[str] = set()
        for tag in tags:
            if require_complete and tag not in by_tag:
                return _abstained("verification_failed")
            if tag in seen or tag not in by_tag:
                continue
            seen.add(tag)
            if tag not in citation_index:
                chunk = by_tag[tag].chunk
                citation_index[tag] = len(citations)
                citations.append(
                    Citation(
                        chunk_id=chunk.chunk_id,
                        filing_accession=chunk.filing_accession,
                        section_key=chunk.section_key,
                        chunk_index=chunk.chunk_index,
                        char_start=chunk.char_start,
                        char_end=chunk.char_end,
                        quote=chunk.text,
                        ticker=chunk.ticker,
                        form_type=chunk.form_type,
                        fiscal_year=chunk.fiscal_year,
                        cik=chunk.cik,
                    )
                )
            valid.append(citation_index[tag])
        if valid:
            claims.append(Claim(text=text, citation_indexes=tuple(valid)))

    if not claims:
        return _abstained("no_supported_claims")

    return AnswerResult(
        status="answered",
        answer=" ".join(claim.text for claim in claims),
        claims=tuple(claims),
        citations=tuple(citations),
        abstain_reason=None,
    )
