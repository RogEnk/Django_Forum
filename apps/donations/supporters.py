from decimal import Decimal

from django.db.models import DecimalField, Exists, F, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce

from .models import DonationSettings, Payment, PaymentAdjustment


def supporter_ids(user_ids):
    if not user_ids:
        return set()
    if not DonationSettings.objects.filter(
        mode=DonationSettings.SANDBOX, sandbox_checkout_enabled=True, financial_review_required=False,
    ).exists():
        return set()
    adjustments = PaymentAdjustment.objects.filter(payment_id=OuterRef("pk"))
    totals = adjustments.values("payment_id").annotate(total=Sum("amount_usd")).values("total")
    money = DecimalField(max_digits=12, decimal_places=2)
    payments = (
        Payment.objects.filter(
            user_id__in=user_ids, user__show_supporter_badge=True, status=Payment.COMPLETED,
            environment=DonationSettings.SANDBOX, net_usd__gt=0,
        )
        .filter(~Exists(adjustments.filter(amount_usd__isnull=True)))
        .annotate(adjusted_net=F("net_usd") + Coalesce(Subquery(totals), Value(Decimal("0.00"), output_field=money)))
        .filter(adjusted_net__gt=0)
    )
    return set(payments.values_list("user_id", flat=True))
