"""Capture local API outcomes in the JSONL format consumed by replay."""

from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, Field

from evals.golden import GoldenItem
from evals.runner import Citation, ReplayError, ReplayMeta, ReplayRecord


class _ResponseMeta(BaseModel):
    model: str | None
    latency_ms: int | None = Field(default=None, ge=0)
    cost_usd: Decimal | None = Field(default=None, ge=0)


class _Source(BaseModel):
    accession: str
    section_key: str


class _AnswerResponse(BaseModel):
    status: Literal["answered", "abstained"]
    answer: str | None
    citations: tuple[_Source, ...]
    meta: _ResponseMeta


def _record_answer(
    client: httpx.Client, api_url: str, item: GoldenItem
) -> tuple[ReplayRecord, str | None, str | None]:
    try:
        response = client.post(api_url, json={"question": item.question})
        response.raise_for_status()
        body = _AnswerResponse.model_validate_json(response.text)
    except httpx.HTTPStatusError as exc:
        raise ReplayError(
            f"{item.id}: /ask returned {exc.response.status_code}"
        ) from None
    except httpx.RequestError:
        raise ReplayError(f"{item.id}: could not reach /ask") from None
    except ValueError:
        # The response carries filing excerpts, so omit raw validation errors.
        raise ReplayError(f"{item.id}: invalid /ask response") from None

    prompt = response.headers.get("X-FilingLens-Prompt-Hash")
    return (
        ReplayRecord(
            kind="outcome",
            question=item.question,
            abstained=body.status == "abstained",
            answer_text=body.answer,
            latency_ms=body.meta.latency_ms,
            cost_usd=body.meta.cost_usd,
            citations=tuple(
                Citation(accession=source.accession, section_key=source.section_key)
                for source in body.citations
            ),
        ),
        body.meta.model,
        prompt,
    )


def record_answers(items: Sequence[GoldenItem], api_url: str, dest: Path) -> None:
    if dest.exists() or not dest.parent.is_dir():
        raise ReplayError(f"choose a new replay file in an existing directory: {dest}")

    model_ids: set[str] = set()
    prompt_hashes: set[str] = set()
    records: list[ReplayRecord] = []
    with httpx.Client(timeout=120, trust_env=False) as client:
        for item in items:
            record, model, prompt = _record_answer(client, api_url, item)
            if model:
                model_ids.add(model)
            if prompt:
                prompt_hashes.add(prompt)
            records.append(record)

    meta = ReplayMeta(
        kind="meta",
        model_ids=tuple(sorted(model_ids)),
        prompt_hashes=tuple(sorted(prompt_hashes)),
    )
    with dest.open("x", encoding="utf-8") as file:
        file.write(
            "".join(record.model_dump_json() + "\n" for record in [meta, *records])
        )
