"""Deterministic FakeEmbedder — the offline stand-in behind the Embedder seam.

Feature-hashing (the "hashing trick"): each lowercased word token is hashed to a
bucket and a sign with ``hashlib.blake2b`` (NOT the built-in ``hash()``, whose
str hashing is per-process randomized), accumulated, then L2-normalized. Two
texts sharing terms therefore land nearer in cosine space, so dense ranking over
this embedder is meaningful — while every unit test stays offline and stable
across processes. The real bge bi-encoder slots in behind the same protocol; no
model is imported here.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence

_TERM_RE = re.compile(r"\w+")


class FakeEmbedder:
    """A deterministic ``Embedder`` (see ``common.retrieval_types.Embedder``)."""

    def __init__(self, dimension: int = 64) -> None:
        if dimension <= 0:
            raise ValueError("dimension must be positive")
        self.dimension = dimension

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        # The fake uses one path for both; a real bi-encoder may differ (e.g. a
        # bge query instruction prefix). Kept identical so tests are predictable.
        return self._embed(text)

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dimension
        for token in _TERM_RE.findall(text.lower()):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=9).digest()
            bucket = int.from_bytes(digest[:8], "big") % self.dimension
            sign = 1.0 if digest[8] & 1 else -1.0
            vec[bucket] += sign
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:  # empty / tokenless text
            return vec
        return [v / norm for v in vec]
