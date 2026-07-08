"""Section-aware chunker: section normalized text -> ``Chunk``s.

A token-budgeted sliding window with overlap. Offsets index into the section's
normalized text so that ``text[char_start:char_end] == chunk.text`` exactly —
the property that lets a citation point back to a precise span. The tokenizer is
a seam (``token_spans``): the default is a dependency-free whitespace tokenizer;
the real bge tokenizer slots in behind the same signature at merge, so this
module never imports a model and every test runs offline.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from common.retrieval_types import Chunk

# A tokenizer maps text to token (start, end) char spans over that same text.
TokenSpans = Callable[[str], list[tuple[int, int]]]

_TOKEN_RE = re.compile(r"\S+")


def whitespace_token_spans(text: str) -> list[tuple[int, int]]:
    """Default tokenizer: whitespace-delimited tokens as (start, end) char spans."""
    return [(m.start(), m.end()) for m in _TOKEN_RE.finditer(text)]


def chunk_section(
    *,
    text: str,
    filing_accession: str,
    ticker: str,
    cik: str,
    form_type: str,
    fiscal_year: int,
    section_key: str,
    max_tokens: int = 350,
    overlap_tokens: int = 50,
    token_spans: TokenSpans = whitespace_token_spans,
) -> list[Chunk]:
    """Chunk one section's normalized ``text`` into overlapping ``Chunk``s.

    Windows hold up to ``max_tokens`` tokens and advance by
    ``max_tokens - overlap_tokens``. A chunk's span runs from its first token's
    start to its last token's end, so ``text[char_start:char_end]`` reproduces
    the chunk text verbatim. Whitespace-only / empty sections yield no chunks.
    """
    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")
    if not 0 <= overlap_tokens < max_tokens:
        raise ValueError("overlap_tokens must satisfy 0 <= overlap_tokens < max_tokens")

    spans = token_spans(text)
    if not spans:
        return []

    step = max_tokens - overlap_tokens
    n = len(spans)
    chunks: list[Chunk] = []
    start_tok = 0
    chunk_index = 0
    while True:
        window = spans[start_tok : start_tok + max_tokens]
        char_start = window[0][0]
        char_end = window[-1][1]
        chunks.append(
            Chunk(
                chunk_id=f"{filing_accession}:{section_key}:{chunk_index}",
                filing_accession=filing_accession,
                ticker=ticker,
                cik=cik,
                form_type=form_type,
                fiscal_year=fiscal_year,
                section_key=section_key,
                chunk_index=chunk_index,
                text=text[char_start:char_end],
                char_start=char_start,
                char_end=char_end,
                token_count=len(window),
            )
        )
        if start_tok + max_tokens >= n:
            break
        start_tok += step
        chunk_index += 1
    return chunks
