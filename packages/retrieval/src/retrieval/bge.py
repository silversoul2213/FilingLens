"""Real bge bi-encoder behind the ``Embedder`` protocol.

``bge-small-en-v1.5`` (the pinned CPU embedder). Two bge conventions live here:
the QUERY side gets a short instruction prefix (documents are embedded verbatim),
and every vector is L2-normalized so cosine reduces to a dot product and the
pgvector index stays well-behaved.

The heavy model is kept behind an injected ``encode`` seam: ``__init__`` is pure
and unit-testable offline (inject a fake encoder); the real
``sentence_transformers.SentenceTransformer`` is loaded only by
``from_settings`` (live glue), so importing this module pulls no torch.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from threading import Lock
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from common.config import Settings

# A batch text -> vectors encoder (the model, or a fake in tests).
Encode = Callable[[list[str]], list[list[float]]]


def _l2_normalize(vec: Sequence[float]) -> list[float]:
    norm = sum(x * x for x in vec) ** 0.5
    if norm == 0.0:  # tokenless input -> keep zeros, never divide by zero
        return list(vec)
    return [x / norm for x in vec]


class BgeEmbedder:
    """An ``Embedder`` wrapping a bge bi-encoder (query prefix + L2-normalize)."""

    def __init__(
        self,
        *,
        dimension: int,
        query_instruction: str,
        encode: Encode,
    ) -> None:
        self.dimension = dimension
        self._query_instruction = query_instruction
        self._encode = encode

    @classmethod
    def from_settings(cls, settings: Settings) -> BgeEmbedder:
        """Load the real SentenceTransformer (live glue — never on the test path)."""
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(settings.embedding_model)
        encode_lock = Lock()

        def encode(texts: list[str]) -> list[list[float]]:
            # The shared tokenizer and model are used by multiple API worker threads.
            with encode_lock:
                rows = model.encode(texts)
            return [[float(x) for x in row] for row in rows]

        return cls(
            dimension=settings.embedding_dimension,
            query_instruction=settings.embedding_query_instruction,
            encode=encode,
        )

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [_l2_normalize(v) for v in self._encode(list(texts))]

    def embed_query(self, text: str) -> list[float]:
        # bge s2p retrieval: prefix the QUERY (only) with the instruction.
        prefixed = f"{self._query_instruction} {text}"
        return _l2_normalize(self._encode([prefixed])[0])
