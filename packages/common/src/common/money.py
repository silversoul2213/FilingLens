"""Money / XBRL value coercion to ``Decimal``.

Single choke point for turning external numeric values (XBRL facts, costs,
user-supplied numbers) into ``Decimal``. Enforces the CLAUDE.md hard rule
"money is ``Decimal``, never ``float``": ``float`` inputs are lossy and
therefore rejected rather than silently coerced.
"""

from decimal import Decimal, InvalidOperation


def to_decimal(value: object) -> Decimal:
    """Coerce ``value`` to ``Decimal``, refusing lossy or nonsensical inputs.

    Accepts:
        * ``Decimal`` — returned unchanged (scale preserved).
        * ``int`` — exact conversion.
        * ``str`` — parsed exactly (e.g. ``"1234.56"``).

    Raises:
        TypeError: for ``float`` (lossy), ``bool`` (an ``int`` subclass that
            must not become ``Decimal(1)``), or any other type.
        ValueError: for a string that is not a valid decimal literal.
    """
    if isinstance(value, bool):
        raise TypeError(f"money must not be bool, got {value!r}")
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, str):
        try:
            return Decimal(value)
        except InvalidOperation as exc:
            raise ValueError(f"not a valid decimal string: {value!r}") from exc
    raise TypeError(f"money must be str, int, or Decimal, not {type(value).__name__}")
