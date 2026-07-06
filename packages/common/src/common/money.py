"""Money / XBRL value coercion to ``Decimal``.

Stub for the TDD red step — deliberately returns the wrong value so the
contract in ``tests/test_money.py`` fails on assertions, not on import.
"""

from decimal import Decimal


def to_decimal(value: object) -> Decimal:
    return Decimal("0")
