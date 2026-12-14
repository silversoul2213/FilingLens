"""Execute a typed table plan against exact filing accessions in local Postgres."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from pydantic import ValidationError

from agents.table import QueryPlan, TableError, execute_table
from api.db import build_engine, make_sessionmaker
from api.repos.facts import SqlFactReader
from common.config import get_settings


async def _run(plan: QueryPlan) -> None:
    engine = build_engine(get_settings().database_url)
    try:
        result = await execute_table(plan, SqlFactReader(make_sessionmaker(engine)))
    finally:
        await engine.dispose()
    print(
        json.dumps(
            {
                "operation": plan.operation,
                "value": format(result.value, "f"),
                "unit": result.unit,
                "inputs": [
                    {
                        **entry.source.model_dump(),
                        "taxonomy": entry.fact.taxonomy,
                        "tag": entry.fact.tag,
                        "unit": entry.fact.unit,
                        "value": format(entry.fact.value, "f"),
                        "period_end": entry.fact.period_end.isoformat(),
                    }
                    for entry in result.inputs
                ],
            },
            indent=2,
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    args = parser.parse_args()
    try:
        plan = QueryPlan.model_validate_json(args.plan.read_text())
        asyncio.run(_run(plan))
    except (OSError, TableError, ValidationError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
