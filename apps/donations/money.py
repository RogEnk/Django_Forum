from decimal import Decimal, InvalidOperation, ROUND_CEILING

from django.core.exceptions import ValidationError


CENT = Decimal("0.01")


def gross_for_net(amount, rate, fixed):
    """Estimate the USD charge needed to cover a percentage and fixed fee."""
    for value in (amount, rate, fixed):
        if not isinstance(value, Decimal) or not value.is_finite():
            raise ValidationError("Amounts and rates must be finite decimal values.")
    if rate < 0 or rate >= 1 or fixed < 0:
        raise ValidationError("Enter a valid fee rate and fixed fee.")
    try:
        if amount <= 0 or amount != amount.quantize(CENT):
            raise ValidationError("Enter a positive amount in whole cents.")
        return ((amount + fixed) / (1 - rate)).quantize(CENT, rounding=ROUND_CEILING)
    except InvalidOperation as exc:
        raise ValidationError("Amount or fee is too large.") from exc
