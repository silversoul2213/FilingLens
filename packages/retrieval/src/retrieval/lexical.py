"""Deterministic lexical ranker (TF-IDF) — the offline stand-in for Postgres FTS.

Ranks candidate chunks by query-term overlap so retrieval's lexical leg is fully
unit-testable without a database. At merge the DB-backed searcher swaps this for
an FTS ``ts_rank`` query over the ``tsv`` column; the fusion logic downstream
(RRF) consumes a ranking either way, so it does not care which produced it.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence

from common.retrieval_types import Chunk

_TERM_RE = re.compile(r"\w+")


def _terms(text: str) -> list[str]:
    return _TERM_RE.findall(text.lower())


def lexical_scores(query: str, chunks: Sequence[Chunk]) -> dict[str, float]:
    """TF-IDF score per ``chunk_id`` for ``query`` over the ``chunks`` corpus.

    ``idf(t) = ln(1 + N / df(t))`` (smoothed, always positive); a chunk's score
    is ``sum(tf(t, chunk) * idf(t))`` over query terms it contains. Chunks with
    no query term score ``0.0``. DF/IDF are computed over the provided candidate
    corpus — the analog of ranking within an FTS result set.
    """
    query_terms = set(_terms(query))
    n = len(chunks)
    scores: dict[str, float] = {c.chunk_id: 0.0 for c in chunks}
    if not query_terms or n == 0:
        return scores

    doc_terms: dict[str, Counter[str]] = {
        c.chunk_id: Counter(_terms(c.text)) for c in chunks
    }
    df: dict[str, int] = {
        term: sum(1 for tf in doc_terms.values() if tf[term] > 0)
        for term in query_terms
    }

    for c in chunks:
        tf = doc_terms[c.chunk_id]
        score = 0.0
        for term in query_terms:
            count = tf[term]
            if count and df[term]:
                score += count * math.log(1.0 + n / df[term])
        scores[c.chunk_id] = score
    return scores


def rank_lexical(query: str, chunks: Sequence[Chunk]) -> list[Chunk]:
    """Chunks with a positive lexical score, best-first; ties broken by chunk_id."""
    scores = lexical_scores(query, chunks)
    hits = [c for c in chunks if scores[c.chunk_id] > 0.0]
    hits.sort(key=lambda c: (-scores[c.chunk_id], c.chunk_id))
    return hits
