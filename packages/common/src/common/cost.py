"""Standard USD inference estimates for models supported by FilingLens."""

from decimal import Decimal

# Standard first-party API input and output rates per million tokens.
# https://platform.claude.com/docs/en/models/haiku-4-5/overview
_HAIKU_RATES = (Decimal("1"), Decimal("5"))
_RATES = {
    "claude-haiku-4-5": _HAIKU_RATES,
    "claude-haiku-4-5-20251001": _HAIKU_RATES,
}


def estimate_model_cost(
    model: str, input_tokens: int, output_tokens: int
) -> Decimal | None:
    rates = _RATES.get(model)
    if rates is None:
        return None
    input_rate, output_rate = rates
    return (input_tokens * input_rate + output_tokens * output_rate) / 1_000_000
