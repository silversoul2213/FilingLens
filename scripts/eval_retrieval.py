"""Compare real dense, lexical, hybrid and reranked search on a draft sample."""

from __future__ import annotations

import argparse
import json
import math
import time
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import mean, median

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from api.db import build_sync_engine
from common.config import get_settings
from common.retrieval_types import Chunk, SearchFilters
from evals.metrics.retrieval import score_ranking
from retrieval.bge import BgeEmbedder
from retrieval.db_search import DbHybridSearcher
from retrieval.reranker import CrossEncoderReranker, cross_encoder_scorer

_DRAFT = (
    Path(__file__).resolve().parents[1] / "packages/evals/drafts/retrieval_dev.jsonl"
)


class Reference(BaseModel, extra="forbid"):
    id: str
    query: str
    ticker: str
    fiscal_year: int
    form_type: str
    accession: str
    section: str
    source: str

    @property
    def target(self) -> tuple[str, int, str, str, str]:
        return (
            self.ticker,
            self.fiscal_year,
            self.form_type,
            self.accession,
            self.section,
        )

    def rank(self, chunks: Sequence[Chunk]) -> int | None:
        return next(
            (
                rank
                for rank, chunk in enumerate(chunks, 1)
                if (chunk.filing_accession, chunk.section_key)
                == (self.accession, self.section)
            ),
            None,
        )


@dataclass(frozen=True)
class Result:
    rank: int | None
    elapsed_ms: float


def _validate_corpus(session: Session, cases: list[Reference]) -> None:
    sql = text(
        "SELECT DISTINCT ticker, fiscal_year, form_type, filing_accession, section_key "
        "FROM chunks WHERE filing_accession = ANY(:accessions)"
    )
    rows = session.execute(
        sql, {"accessions": list({case.accession for case in cases})}
    )
    indexed = {tuple(row) for row in rows}
    missing = [case.id for case in cases if case.target not in indexed]
    if missing:
        raise ValueError(f"Missing retrieval labels in the index: {', '.join(missing)}")


def _sample(
    searcher: DbHybridSearcher,
    reranker: CrossEncoderReranker,
    case: Reference,
    candidate_k: int,
    rerank_k: int,
) -> dict[str, Result]:
    filters = SearchFilters(
        ticker=case.ticker, form_type=case.form_type, fiscal_year=case.fiscal_year
    )
    start = time.perf_counter()
    dense = searcher.search_dense(case.query, filters)
    dense_done = time.perf_counter()
    lexical = searcher.search_lexical(case.query, filters)
    lexical_done = time.perf_counter()
    hybrid = searcher.fuse(dense, lexical)[:candidate_k]
    hybrid_done = time.perf_counter()
    reranked = reranker.rerank(case.query, hybrid[:rerank_k], top_k=10)
    done = time.perf_counter()
    return {
        "dense": Result(case.rank(dense), (dense_done - start) * 1000),
        "fts": Result(case.rank(lexical), (lexical_done - dense_done) * 1000),
        "hybrid": Result(
            case.rank([r.chunk for r in hybrid]), (hybrid_done - start) * 1000
        ),
        "reranked": Result(
            case.rank([r.chunk for r in reranked]), (done - start) * 1000
        ),
    }


def _report(results: dict[str, list[Result]]) -> None:
    print("| Mode | Recall@10 | MRR@10 | nDCG@5 | Warm p50 ms | Warm p95 ms | n |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    for mode, rows in results.items():
        scores = [score_ranking(r.rank) for r in rows]
        times = sorted(r.elapsed_ms for r in rows)
        print(
            f"| {mode} | {mean(s.recall_at_10 for s in scores):.4f} "
            f"| {mean(s.reciprocal_rank_at_10 for s in scores):.4f} "
            f"| {mean(s.ndcg_at_5 for s in scores):.4f} "
            f"| {median(times):.1f} | {times[math.ceil(0.95 * len(times)) - 1]:.1f} "
            f"| {len(rows)} |"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=_DRAFT)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--candidate-k", type=int)
    parser.add_argument("--rerank-k", type=int)
    parser.add_argument("--torch-threads", type=int)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    settings = get_settings()
    candidate_k = args.candidate_k or settings.answer_candidate_k
    rerank_k = (
        args.rerank_k
        if args.rerank_k is not None
        else min(candidate_k, max(10, settings.answer_rerank_candidate_k))
    )
    if candidate_k < 10 or not 10 <= rerank_k <= candidate_k:
        parser.error("Candidate counts must satisfy 10 <= rerank-k <= candidate-k")
    if args.torch_threads is not None:
        import torch

        torch.set_num_threads(args.torch_threads)

    cases = [
        Reference.model_validate_json(line)
        for line in args.dataset.read_text().splitlines()
        if line.strip()
    ]
    if not cases or len({case.id for case in cases}) != len(cases):
        parser.error("Dataset must contain questions with unique IDs")
    if args.limit is not None:
        if args.limit <= 0:
            parser.error("--limit must be positive")
        cases = cases[: args.limit]

    embedder = BgeEmbedder.from_settings(settings)
    reranker = CrossEncoderReranker(
        cross_encoder_scorer(
            settings.reranker_model, max_length=settings.reranker_max_length
        )
    )
    results: dict[str, list[Result]] = defaultdict(list)
    details = []
    engine = build_sync_engine(settings.database_url)
    try:
        with Session(engine) as session:
            _validate_corpus(session, cases)
            searcher = DbHybridSearcher(session, embedder, candidate_k=candidate_k)
            print(
                f"n={len(cases)}, candidate_k={candidate_k}, rerank_k={rerank_k}, "
                f"models={settings.embedding_model}, {settings.reranker_model}, "
                f"torch_threads={args.torch_threads or 'default'}",
                flush=True,
            )
            for case in cases[:2]:
                _sample(searcher, reranker, case, candidate_k, rerank_k)
            for index, case in enumerate(cases, 1):
                sample = _sample(searcher, reranker, case, candidate_k, rerank_k)
                for mode, result in sample.items():
                    results[mode].append(result)
                details.append(
                    {
                        "id": case.id,
                        **{
                            mode: {"rank": r.rank, "ms": r.elapsed_ms}
                            for mode, r in sample.items()
                        },
                    }
                )
                if index % 10 == 0:
                    print(f"Scored {index}/{len(cases)}", flush=True)
    finally:
        engine.dispose()
    _report(results)
    if args.out:
        args.out.write_text("".join(json.dumps(row) + "\n" for row in details))


if __name__ == "__main__":
    main()
