"""Context assembly: reranked chunks -> the tagged block the model may cite.

``citation_tag`` is the single derivation of a chunk's citation identity; both
the rendered context labels and the ``by_tag`` validation index come from it,
so the citation parser can only ever accept tags this module offered. Chunk
text is treated strictly as data — nothing inside it can add a tag.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from common.retrieval_types import Chunk, RetrievedChunk


@dataclass(frozen=True, slots=True)
class AnswerContext:
    """The rendered <context> block plus the tag -> chunk validation index.

    ``by_tag`` keys are NORMALIZED tags (``normalize_tag``) so they meet
    repaired model tags in the same form regardless of source-chunk casing.
    """

    rendered: str
    by_tag: Mapping[str, RetrievedChunk]


def citation_tag(chunk: Chunk) -> str:
    """The citation identity of a chunk: accession:section_key:chunk_index."""
    return f"{chunk.filing_accession}:{chunk.section_key}:{chunk.chunk_index}"


def normalize_tag(tag: str) -> str:
    """Canonical tag form shared by index construction and citation repair:
    whitespace removed, lowercased. Nothing else — never fuzzy."""
    return re.sub(r"\s+", "", tag).lower()


def build_context(
    chunks: Sequence[RetrievedChunk], *, max_chunks: int
) -> AnswerContext:
    """Render the first ``max_chunks`` chunks, best-first, as citable blocks."""
    kept = list(chunks[:max_chunks])
    blocks = [f"[{citation_tag(rc.chunk)}]\n{rc.chunk.text}" for rc in kept]
    body = "\n\n".join(blocks)
    rendered = f"<context>\n{body}\n</context>" if blocks else "<context>\n</context>"
    return AnswerContext(
        rendered=rendered,
        by_tag={normalize_tag(citation_tag(rc.chunk)): rc for rc in kept},
    )


def render_user_message(context: AnswerContext, question: str) -> str:
    """Context first (stable), question last (volatile) — cache-friendly order."""
    return f"{context.rendered}\n\nQuestion: {question}"
