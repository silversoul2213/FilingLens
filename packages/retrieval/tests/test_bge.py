"""Real bge bi-encoder logic — prefix + L2-normalize — tested offline.

The heavy ``SentenceTransformer`` is wired only in ``BgeEmbedder.from_settings``
(live glue, exercised by the backfill + smoke). These unit tests inject a fake
``encode`` seam, so no torch and no model download: they specify that the QUERY
gets the instruction prefix, documents are embedded verbatim, and both are
L2-normalized.
"""

from __future__ import annotations

import pytest
from retrieval.bge import BgeEmbedder

from common.retrieval_types import Embedder


def test_bge_satisfies_the_embedder_protocol() -> None:
    emb = BgeEmbedder(
        dimension=2,
        query_instruction="INSTR:",
        encode=lambda texts: [[1.0, 0.0] for _ in texts],
    )
    assert isinstance(emb, Embedder)
    assert emb.dimension == 2


def test_embed_query_prepends_instruction_and_l2_normalizes() -> None:
    seen: list[str] = []

    def encode(texts: list[str]) -> list[list[float]]:
        seen.extend(texts)
        return [[3.0, 4.0]]  # norm 5 -> expect [0.6, 0.8]

    emb = BgeEmbedder(dimension=2, query_instruction="Represent:", encode=encode)

    vec = emb.embed_query("net sales")

    assert seen == ["Represent: net sales"]  # instruction on the QUERY side only
    assert vec == pytest.approx([0.6, 0.8])


def test_embed_documents_are_verbatim_and_normalized() -> None:
    seen: list[str] = []

    def encode(texts: list[str]) -> list[list[float]]:
        seen.extend(texts)
        return [[0.0, 2.0], [3.0, 4.0]]

    emb = BgeEmbedder(dimension=2, query_instruction="Represent:", encode=encode)

    vecs = emb.embed_documents(["alpha", "bravo"])

    assert seen == ["alpha", "bravo"]  # documents embedded WITHOUT the instruction
    assert vecs[0] == pytest.approx([0.0, 1.0])
    assert vecs[1] == pytest.approx([0.6, 0.8])


def test_embed_documents_empty_returns_empty() -> None:
    emb = BgeEmbedder(dimension=2, query_instruction="x", encode=lambda texts: [])
    assert emb.embed_documents([]) == []


def test_zero_vector_stays_zero_not_nan() -> None:
    # A tokenless input can yield a zero vector; normalization must not divide by
    # zero (which would poison the pgvector index with NaNs).
    emb = BgeEmbedder(
        dimension=2, query_instruction="x", encode=lambda texts: [[0.0, 0.0]]
    )
    assert emb.embed_query("") == [0.0, 0.0]
