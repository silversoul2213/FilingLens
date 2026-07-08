"""FilingLens retrieval: chunker, embedder, lexical + hybrid search, reranker.

Pure, offline-testable retrieval logic built against the frozen
``common.retrieval_types`` contract (``Chunk`` / ``Embedder`` / ``Reranker`` /
``HybridSearcher``). The pgvector+FTS-backed ``HybridSearcher`` adapter and the
real bge / cross-encoder models slot in behind these same seams at the Day-1
merge; nothing here imports a model or a database.
"""

from retrieval.chunker import chunk_section, whitespace_token_spans
from retrieval.embedder import FakeEmbedder
from retrieval.fusion import reciprocal_rank_fusion
from retrieval.lexical import lexical_scores, rank_lexical
from retrieval.reranker import CrossEncoderReranker, Scorer
from retrieval.search import InMemoryHybridSearcher

__all__ = [
    "CrossEncoderReranker",
    "FakeEmbedder",
    "InMemoryHybridSearcher",
    "Scorer",
    "chunk_section",
    "lexical_scores",
    "rank_lexical",
    "reciprocal_rank_fusion",
    "whitespace_token_spans",
]
