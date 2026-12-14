"""Ranking metrics for a query with one labeled evidence target."""

from dataclasses import dataclass
from math import log2


@dataclass(frozen=True)
class RankingScore:
    recall_at_10: float
    reciprocal_rank_at_10: float
    ndcg_at_5: float


def score_ranking(first_relevant_rank: int | None) -> RankingScore:
    """Count the first relevant hit, including when multiple chunks overlap it."""
    if first_relevant_rank is None or first_relevant_rank > 10:
        return RankingScore(0.0, 0.0, 0.0)
    if first_relevant_rank < 1:
        raise ValueError("Retrieval ranks start at one")
    return RankingScore(
        recall_at_10=1.0,
        reciprocal_rank_at_10=1 / first_relevant_rank,
        ndcg_at_5=1 / log2(first_relevant_rank + 1)
        if first_relevant_rank <= 5
        else 0.0,
    )
