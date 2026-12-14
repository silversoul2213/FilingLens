"""Measure concurrent local /ask latency with real retrieval and scripted synthesis."""

from __future__ import annotations

import argparse
import asyncio
import math
import re
import time
from statistics import median

import httpx
import structlog

from agents.synthesizer import ModelReply
from api.deps import get_answer_model
from api.main import create_app

_ACCESSION = "0001045810-26-000021"
_REQUEST = {
    "question": "What was NVIDIA's total revenue in fiscal year 2026?",
    "filters": {"ticker": "NVDA", "fiscal_year": 2026},
}


class FixtureModel:
    async def generate(self, *, system: str, user: str) -> ModelReply:
        for tag, excerpt in re.findall(
            r"^\[([^\[\]]+)\]\n(.*?)(?=\n\n\[|\n</context>)", user, re.M | re.S
        ):
            if tag.startswith(f"{_ACCESSION}:item_15:") and "215,938" in excerpt:
                return ModelReply(
                    text=f"NVDA revenue in FY2026 was $215,938 million. [{tag}]",
                    model="local-load-fixture",
                    input_tokens=0,
                    output_tokens=0,
                    stop_reason="end_turn",
                )
        return ModelReply(
            "INSUFFICIENT_EVIDENCE", "local-load-fixture", 0, 0, "end_turn"
        )


async def _measure(client: httpx.AsyncClient) -> tuple[float, bool]:
    started = time.perf_counter()
    response = await client.post("/ask", json=_REQUEST)
    seconds = time.perf_counter() - started
    if response.status_code != 200:
        return seconds, False
    answer = response.json()
    valid = (
        answer["status"] == "answered"
        and answer["claims"][0]["fact"]["value"] == "215938000000"
        and answer["citations"][0]["accession"] == _ACCESSION
    )
    return seconds, valid


async def _run(concurrency: int, batches: int, target: float) -> int:
    app = create_app()
    app.dependency_overrides[get_answer_model] = FixtureModel
    # Retain warnings/errors so failures are diagnosable without the per-ask trace.
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(30))
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://local") as client,
    ):
        _, ready = await _measure(client)
        if not ready:
            print("Warmup failed to retrieve and verify the NVIDIA fixture.")
            return 1
        results = []
        for _ in range(batches):
            results.extend(
                await asyncio.gather(*(_measure(client) for _ in range(concurrency)))
            )
    elapsed = sorted(seconds for seconds, _ in results)
    valid = sum(ok for _, ok in results)
    n = len(elapsed)
    p95 = elapsed[math.ceil(0.95 * n) - 1]
    print(
        f"concurrency={concurrency} batches={batches} verified={valid}/{n} "
        f"p50={median(elapsed):.3f}s p95={p95:.3f}s target={target:.3f}s "
        f"transport=in-process provider=fixture"
    )
    return int(valid != n or p95 > target)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--batches", type=int, default=3)
    parser.add_argument("--p95-target", type=float, default=3.0)
    parser.add_argument("--torch-threads", type=int, default=4)
    args = parser.parse_args()
    if min(args.concurrency, args.batches, args.torch_threads) < 1 or (
        not math.isfinite(args.p95_target) or args.p95_target <= 0
    ):
        parser.error("Counts and latency target must be positive and finite")

    import torch

    torch.set_num_threads(args.torch_threads)
    return asyncio.run(_run(args.concurrency, args.batches, args.p95_target))


if __name__ == "__main__":
    raise SystemExit(main())
