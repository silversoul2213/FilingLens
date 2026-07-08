"""Money / XBRL value coercion to ``Decimal``.

Single choke point for turning external numeric values (XBRL facts, costs,
user-supplied numbers) into ``Decimal``. Enforces the CLAUDE.md hard rule
"money is ``Decimal``, never ``float``": ``float`` inputs are lossy and are
rejected rather than silently coerced. Non-finite values (``NaN``/``Infinity``)
are refused too — they are valid ``Decimal`` literals but nonsensical as money
and silently corrupt sums and comparisons.
"""

from decimal import Decimal, InvalidOperation


def to_decimal(value: object) -> Decimal:
    """Coerce ``value`` to a finite ``Decimal``, refusing lossy/nonsensical input.

    Accepts:
        * ``Decimal`` — returned unchanged (scale preserved), if finite.
        * ``int`` — exact conversion.
        * ``str`` — parsed exactly (e.g. ``"1234.56"``), if finite.

    Raises:
        TypeError: for ``float`` (lossy), ``bool`` (an ``int`` subclass that
            must not become ``Decimal(1)``), or any other type.
        ValueError: for a string that is not a valid decimal literal, or for a
            non-finite value (``NaN``, ``sNaN``, ``Infinity``, ``-Infinity``).
    """
    if isinstance(value, bool):
        raise TypeError(f"money must not be bool, got {value!r}")
    if isinstance(value, int):
        return Decimal(value)  # ints are always finite
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, str):
        try:
            result = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError(f"not a valid decimal string: {value!r}") from exc
    else:
        raise TypeError(
            f"money must be str, int, or Decimal, not {type(value).__name__}"
        )

    if not result.is_finite():
        raise ValueError(f"money must be a finite number, got {value!r}")
    return result
