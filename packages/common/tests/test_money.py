"""Contract for ``common.money.to_decimal`` — the money/XBRL coercion guard.

Hard rule (CLAUDE.md): money is ``Decimal``, never ``float``. ``to_decimal``
accepts ``str`` / ``int`` / ``Decimal`` and refuses lossy or nonsensical inputs
so a thousands/millions or float-rounding bug cannot slip through downstream.

Expected values are constructed independently (not copied from any output).
"""

from decimal import Decimal

import pytest

from common.money import to_decimal


def test_to_decimal_parses_decimal_string_exactly() -> None:
    assert to_decimal("1234.56") == Decimal("1234.56")


def test_to_decimal_accepts_int() -> None:
    assert to_decimal(1_000_000) == Decimal(1_000_000)


def test_to_decimal_passes_through_decimal_preserving_scale() -> None:
    result = to_decimal(Decimal("2.50"))

    assert result == Decimal("2.50")
    # Trailing zero (scale) must be preserved, not normalized to "2.5".
    assert str(result) == "2.50"


def test_to_decimal_rejects_float() -> None:
    # "Money is Decimal, never float" — a binary float is lossy and forbidden.
    with pytest.raises(TypeError):
        to_decimal(1.23)


def test_to_decimal_rejects_bool() -> None:
    # bool is an int subclass; True must not silently become Decimal(1).
    with pytest.raises(TypeError):
        to_decimal(True)


def test_to_decimal_rejects_none() -> None:
    with pytest.raises(TypeError):
        to_decimal(None)


def test_to_decimal_rejects_non_numeric_string() -> None:
    with pytest.raises(ValueError):
        to_decimal("not a number")


@pytest.mark.parametrize("bad", ["NaN", "sNaN", "Infinity", "-Infinity"])
def test_to_decimal_rejects_non_finite_string(bad: str) -> None:
    # NaN / Infinity are valid Decimal literals but nonsensical as money: they
    # silently corrupt sums and comparisons (NaN != NaN). They must be refused.
    with pytest.raises(ValueError):
        to_decimal(bad)


def test_to_decimal_rejects_non_finite_decimal() -> None:
    with pytest.raises(ValueError):
        to_decimal(Decimal("NaN"))
