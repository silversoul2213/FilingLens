"""DB-backed hybrid searcher: pgvector dense + Postgres FTS behind the protocol.

The synchronous adapter the ``CONTRACT_DAY1.md`` §6 merge wires on ``main``. It
issues two ranked queries over the ``chunks`` table — a pgvector cosine leg
(``embedding <=> query``) and a Postgres FTS leg (``ts_rank_cd`` over the
generated ``tsv``) — and fuses them with the same ``reciprocal_rank_fusion`` the
in-memory searcher uses, so only the row source differs.

Synchronous by design: it satisfies the frozen, synchronous ``HybridSearcher``
protocol verbatim (an async ``search`` would return a coroutine and break the
contract). On the async request path it is called via ``run_in_threadpool``. It
reads only ``chunks`` columns via Core ``text()`` SQL — never the ingestion ORM —
so ``retrieval`` keeps no dependency on ``ingestion``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from common.retrieval_types import Chunk, Embedder, RetrievedChunk, SearchFilters
from retrieval.fusion import reciprocal_rank_fusion

# The columns needed to reconstruct a ``common.retrieval_types.Chunk`` — exactly
# its field names, so a result row unpacks straight into the dataclass.
_CHUNK_COLUMNS = (
    "chunk_id, filing_accession, ticker, cik, form_type, fiscal_year, "
    "section_key, chunk_index, text, char_start, char_end, token_count"
)

# SearchFilters attributes that map 1:1 to a ``chunks`` column of the same name.
_FILTER_FIELDS = ("ticker", "form_type", "fiscal_year", "section_key")
_WEBSEARCH_OPERATOR = re.compile(r'"|\bor\b|(?<!\w)-(?=\w)', re.IGNORECASE)
_TERM = re.compile(r"[^\W_]+")
_RELAXED_TERM_LIMIT = 32


def _vector_literal(vec: Sequence[float]) -> str:
    """pgvector text literal (``[0.1,0.2,...]``), cast to ``::vector`` in SQL."""
    return "[" + ",".join(str(float(x)) for x in vec) + "]"


def _filter_clause(filters: SearchFilters) -> tuple[str, dict[str, object]]:
    """Build a `` AND col = :col`` fragment + params for the set filters."""
    parts: list[str] = []
    params: dict[str, object] = {}
    for field in _FILTER_FIELDS:
        value = getattr(filters, field)
        if value is not None:
            parts.append(f" AND {field} = :{field}")
            params[field] = value
    return "".join(parts), params


def _row_to_chunk(row: dict[str, Any]) -> Chunk:
    return Chunk(**row)


class DbHybridSearcher:
    """A ``HybridSearcher`` over the ``chunks`` table (pgvector dense + FTS)."""

    def __init__(
        self,
        session: Session,
        embedder: Embedder,
        *,
        rrf_k: int = 60,
        candidate_k: int = 50,
    ) -> None:
        self._session = session
        self._embedder = embedder
        self._rrf_k = rrf_k
        # How many rows each leg pulls before fusion (the reranker later narrows
        # the fused pool; the README's top-50 -> top-8 shape).
        self._candidate_k = candidate_k

    def search(
        self, query: str, filters: SearchFilters, k: int
    ) -> list[RetrievedChunk]:
        if k <= 0:
            raise ValueError("k must be positive")
        return self.fuse(
            self.search_dense(query, filters), self.search_lexical(query, filters)
        )[:k]

    def fuse(
        self, dense: Sequence[Chunk], lexical: Sequence[Chunk]
    ) -> list[RetrievedChunk]:
        return reciprocal_rank_fusion(dense, lexical, k=self._rrf_k)

    def search_dense(self, query: str, filters: SearchFilters) -> list[Chunk]:
        filter_sql, filter_params = _filter_clause(filters)
        sql = text(
            f"SELECT {_CHUNK_COLUMNS} FROM chunks "
            f"WHERE TRUE{filter_sql} "
            "ORDER BY embedding <=> (:qvec)::vector, chunk_id "
            "LIMIT :cand"
        )
        params: dict[str, object] = {
            **filter_params,
            "qvec": _vector_literal(self._embedder.embed_query(query)),
            "cand": self._candidate_k,
        }
        rows = self._session.execute(sql, params).mappings()
        return [_row_to_chunk(dict(row)) for row in rows]

    def search_lexical(self, query: str, filters: SearchFilters) -> list[Chunk]:
        strict = self._lexical(query, filters, normalization=0)
        if (
            strict
            or filters.ticker is None
            or filters.fiscal_year is None
            or filters.form_type is None
            or _WEBSEARCH_OPERATOR.search(query)
        ):
            return strict

        # Long natural-language questions often contain words absent from the text.
        # Search individual terms only within an already narrowed filing scope.
        terms = list(dict.fromkeys(_TERM.findall(query.casefold())))
        if not 2 <= len(terms) <= _RELAXED_TERM_LIMIT:
            return strict
        return self._lexical(" OR ".join(terms), filters, normalization=2)

    def _lexical(
        self, query: str, filters: SearchFilters, *, normalization: int
    ) -> list[Chunk]:
        filter_sql, filter_params = _filter_clause(filters)
        sql = text(
            f"SELECT {_CHUNK_COLUMNS} FROM chunks "
            "WHERE tsv @@ websearch_to_tsquery('english', :q)"
            f"{filter_sql} "
            "ORDER BY ts_rank_cd(tsv, websearch_to_tsquery('english', :q), :norm) "
            "DESC, chunk_id "
            "LIMIT :cand"
        )
        params: dict[str, object] = {
            **filter_params,
            "q": query,
            "norm": normalization,
            "cand": self._candidate_k,
        }
        rows = self._session.execute(sql, params).mappings()
        return [_row_to_chunk(dict(row)) for row in rows]
