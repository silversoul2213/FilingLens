"""cross_encoder_scorer — score passthrough + non-silent truncation.

Tested offline via injected ``predict`` / ``count_tokens`` seams (no torch, no
model). Specifies that the scorer scores the exact (query, chunk) pair it is
given, returns the model's relevance, and — because a chunk longer than the
model's max sequence length would be silently truncated past the answer — emits
a warning when a pair exceeds ``max_length`` instead of dropping the tail quietly.
"""

from __future__ import annotations

import pytest
from structlog.testing import capture_logs

from retrieval.reranker import cross_encoder_scorer


def test_scorer_returns_the_models_score_for_a_pair() -> None:
    scorer = cross_encoder_scorer(
        "model",
        max_length=512,
        predict=lambda pairs: [0.73],
        count_tokens=lambda query, text: 20,
    )
    assert scorer("what was revenue", "net sales were ...") == pytest.approx(0.73)


def test_scorer_scores_the_exact_query_chunk_pair() -> None:
    seen: list[tuple[str, str]] = []

    def predict(pairs: list[tuple[str, str]]) -> list[float]:
        seen.extend(pairs)
        return [0.5 for _ in pairs]

    scorer = cross_encoder_scorer(
        "m", max_length=512, predict=predict, count_tokens=lambda q, t: 5
    )
    scorer("QUERY", "CHUNK")
    assert seen == [("QUERY", "CHUNK")]


def test_scorer_warns_when_a_pair_exceeds_max_length() -> None:
    scorer = cross_encoder_scorer(
        "m",
        max_length=8,
        predict=lambda pairs: [0.1],
        count_tokens=lambda query, text: 42,
    )
    with capture_logs() as logs:
        scorer("q", "a very long chunk whose tail would be cut")
    events = [e for e in logs if e["event"] == "cross_encoder_input_truncated"]
    assert events
    assert events[0]["tokens"] == 42
    assert events[0]["max_length"] == 8


def test_scorer_is_silent_within_max_length() -> None:
    scorer = cross_encoder_scorer(
        "m",
        max_length=512,
        predict=lambda pairs: [0.9],
        count_tokens=lambda query, text: 100,
    )
    with capture_logs() as logs:
        result = scorer("q", "short enough")
    assert result == pytest.approx(0.9)
    assert not [e for e in logs if e["event"] == "cross_encoder_input_truncated"]
