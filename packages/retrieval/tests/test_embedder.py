"""Deterministic FakeEmbedder: the offline stand-in behind the Embedder seam.

It must be deterministic *across processes* (a persisted index built in one run
must match a query embedded in another), produce unit vectors, and place texts
that share terms nearer in cosine space than disjoint texts — otherwise dense
ranking over it is meaningless. Expected values are derived independently here,
never copied from the implementation.
"""

from __future__ import annotations

import math
import os
import subprocess
import sys

import pytest

from common.retrieval_types import Embedder
from retrieval.embedder import FakeEmbedder


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    return 0.0 if na == 0.0 or nb == 0.0 else dot / (na * nb)


def test_fake_embedder_satisfies_the_embedder_protocol() -> None:
    assert isinstance(FakeEmbedder(dimension=8), Embedder)


def test_vector_length_matches_declared_dimension() -> None:
    emb = FakeEmbedder(dimension=32)
    assert emb.dimension == 32
    assert len(emb.embed_query("net sales revenue")) == 32
    docs = emb.embed_documents(["alpha beta", "gamma"])
    assert [len(v) for v in docs] == [32, 32]


def test_embedding_is_deterministic_within_process() -> None:
    emb1 = FakeEmbedder(dimension=64)
    emb2 = FakeEmbedder(dimension=64)
    text = "Revenue increased driven by cloud services"
    assert emb1.embed_query(text) == emb1.embed_query(text)
    assert emb1.embed_query(text) == emb2.embed_query(text)


def test_embedding_is_stable_across_process_hash_seeds() -> None:
    # Built-in hash() of str is randomized per process; a stable embedder must
    # use a fixed hash (hashlib). Same input under different PYTHONHASHSEED must
    # yield the same vector, or a persisted index would silently corrupt.
    prog = (
        "import json;"
        "from retrieval.embedder import FakeEmbedder;"
        "print(json.dumps(FakeEmbedder(dimension=48)."
        "embed_query('Net sales revenue growth')))"
    )
    outs: list[str] = []
    for seed in ("0", "1", "42"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        res = subprocess.run(
            [sys.executable, "-c", prog],
            capture_output=True,
            text=True,
            env=env,
            check=True,
        )
        outs.append(res.stdout.strip())
    assert outs[0] == outs[1] == outs[2]
    assert outs[0]  # non-empty, i.e. the subprocess actually produced a vector


def test_nonempty_vectors_are_l2_normalized() -> None:
    emb = FakeEmbedder(dimension=64)
    for text in ("net sales", "cloud services revenue", "risk factors"):
        norm = math.sqrt(sum(x * x for x in emb.embed_query(text)))
        assert abs(norm - 1.0) < 1e-9


def test_empty_or_tokenless_text_maps_to_zero_vector() -> None:
    emb = FakeEmbedder(dimension=16)
    assert emb.embed_query("") == [0.0] * 16
    assert emb.embed_query("   \n\t") == [0.0] * 16


def test_distinct_texts_produce_distinct_vectors() -> None:
    emb = FakeEmbedder(dimension=64)
    assert emb.embed_query("apple iphone revenue") != emb.embed_query(
        "microsoft azure cloud"
    )


def test_shared_terms_are_closer_than_disjoint_terms() -> None:
    emb = FakeEmbedder(dimension=128)
    anchor = emb.embed_query("apple services revenue growth")
    overlaps = emb.embed_query("apple services revenue")  # shares 3 terms
    disjoint = emb.embed_query("microsoft azure cloud datacenter")  # shares none
    assert _cosine(anchor, overlaps) > _cosine(anchor, disjoint)


def test_embed_documents_matches_embed_query_for_same_text() -> None:
    # The fake uses one embedding path for both, so batch and single agree.
    emb = FakeEmbedder(dimension=32)
    text = "operating income increased"
    assert emb.embed_documents([text])[0] == emb.embed_query(text)


def test_nonpositive_dimension_raises() -> None:
    with pytest.raises(ValueError):
        FakeEmbedder(dimension=0)
    with pytest.raises(ValueError):
        FakeEmbedder(dimension=-4)
