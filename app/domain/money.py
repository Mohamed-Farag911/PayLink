from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value: Decimal | int | str | float) -> Decimal:
    """Convert an input to an exact two-decimal monetary value."""
    if isinstance(value, float):
        value = str(value)
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def to_piasters(value_egp: Decimal) -> int:
    return int((money(value_egp) * 100).to_integral_exact())


def from_piasters(value: int) -> Decimal:
    return money(Decimal(value) / 100)
