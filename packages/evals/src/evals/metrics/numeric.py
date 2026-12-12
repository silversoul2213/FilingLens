"""Score the amount shown in a replayed answer, including its units and scale."""

import re
from decimal import localcontext

from common.money import to_decimal
from evals.golden import GoldenItem

_SCALES = {"thousand": 3, "million": 6, "billion": 9, "trillion": 12}
_MONEY = re.compile(
    r"(?<![\w$-])(?P<negative>-)?\$\s*"
    r"(?P<value>-?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?)"
    r"(?![0-9]|,[0-9]|\.[0-9]|e[+-]?[0-9])"
    rf"(?:\s+(?P<scale>{'|'.join(_SCALES)})\b)?"
    r"(?:\s+(?P<per_share>per share)\b)?",
    re.IGNORECASE,
)


def numeric_exact(item: GoldenItem, answer: str) -> bool:
    """Return whether one unambiguous, explicit USD or USD/share value matches."""
    matches = list(_MONEY.finditer(answer))
    if len(matches) != 1:
        return False

    match = matches[0]
    negative, value, scale, per_share = match.groups()
    opening = answer[: match.start()].rstrip().endswith("(")
    closing = answer[match.end() :].lstrip().startswith(")")
    unit = "USD/share" if per_share else "USD"
    expected_unit = "USD/share" if item.unit == "USD/shares" else item.unit
    if (
        expected_unit != unit
        or (per_share and scale)
        or opening != closing
        or (opening and negative)
        or ((opening or negative) and value.startswith("-"))
        or re.match(r"\s*[-–—]\s*[0-9]", answer[match.end() :])
    ):
        return False

    displayed = to_decimal(value.replace(",", ""))
    expected = item.expected_decimal()
    tolerance = to_decimal(item.tolerance)
    with localcontext() as context:
        context.prec = max(
            context.prec, len(value) + 12, len(item.expected_value or "")
        )
        normalized = displayed.scaleb(_SCALES.get((scale or "").lower(), 0))
        if opening or negative:
            normalized = -normalized
        return abs(normalized - expected) <= abs(expected) * tolerance
