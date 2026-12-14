from math import log2

import pytest

from evals.metrics.retrieval import score_ranking


def test_retrieval_metrics_use_first_evidence_rank_and_cutoffs() -> None:
    second = score_ranking(2)
    assert second.recall_at_10 == 1
    assert second.reciprocal_rank_at_10 == 0.5
    assert second.ndcg_at_5 == pytest.approx(1 / log2(3))

    tenth = score_ranking(10)
    assert tenth.recall_at_10 == 1
    assert tenth.reciprocal_rank_at_10 == 0.1
    assert tenth.ndcg_at_5 == 0


@pytest.mark.parametrize("rank", [None, 11])
def test_missing_evidence_contributes_zero_to_all_metrics(rank: int | None) -> None:
    result = score_ranking(rank)
    assert result.recall_at_10 == result.reciprocal_rank_at_10 == result.ndcg_at_5 == 0
