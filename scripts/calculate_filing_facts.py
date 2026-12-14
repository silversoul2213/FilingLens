"""Execute a typed fiscal-period plan against exact filing accessions in Postgres."""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from pydantic import ValidationError

from agents.table import QueryPlan, TableError, execute_table
from api.db import build_engine, make_sessionmaker
from api.repos.facts import SqlFactReader
from api.routers.calculate import CalculationResponse
from common.config import get_settings


async def _run(plan: QueryPlan) -> None:
    engine = build_engine(get_settings().database_url)
    try:
        result = await execute_table(plan, SqlFactReader(make_sessionmaker(engine)))
    finally:
        await engine.dispose()
    print(
        CalculationResponse.from_result(plan.operation, result).model_dump_json(
            indent=2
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
