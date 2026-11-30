import hashlib
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from . import checkout
from .models import Campaign, DonationOrder, Payment, PaymentAdjustment, Subscription
from .paypal import PayPalError, _identifier, _usd_amount


def _time(value):
    try:
        result = parse_datetime(value) if isinstance(value, str) else None
    except ValueError as exc:
        raise PayPalError("PayPal transaction time is invalid.") from exc
    if result is None or timezone.is_naive(result):
        raise PayPalError("PayPal transaction time is missing or invalid.")
    return result


def refresh(order_id):
    with transaction.atomic():
        order = DonationOrder.objects.select_for_update().get(pk=order_id)
        if not order.monthly or not order.subscription_id:
            raise PayPalError("This donation has no PayPal subscription.")
        subscription = order.subscription
        response = checkout.paypal_client(order).get_subscription(subscription.paypal_id)
        if (not isinstance(response, dict) or response.get("id") != subscription.paypal_id
                or response.get("plan_id") != order.plan_id
                or response.get("custom_id") != str(order.pk) or response.get("plan_overridden") is not True):
            raise PayPalError("PayPal subscription details do not match the approved request.")
        plan = response.get("plan")
        cycles = plan.get("billing_cycles") if isinstance(plan, dict) else None
        if not isinstance(cycles, list) or len(cycles) != 1 or not isinstance(cycles[0], dict):
            raise PayPalError("PayPal subscription pricing is unavailable.")
        pricing = cycles[0].get("pricing_scheme")
        if (cycles[0].get("sequence") != 1 or not isinstance(pricing, dict)
                or _usd_amount(pricing.get("fixed_price")) != order.amount_usd):
            raise PayPalError("PayPal subscription pricing does not match the approved amount.")
        statuses = {
            "APPROVAL_PENDING": Subscription.PENDING, "APPROVED": Subscription.PENDING,
            "ACTIVE": Subscription.ACTIVE, "SUSPENDED": Subscription.SUSPENDED,
            "CANCELLED": Subscription.CANCELLED, "EXPIRED": Subscription.EXPIRED,
        }
        status = statuses.get(response.get("status"))
        if status is None:
            raise PayPalError("PayPal subscription status is invalid.")
        Subscription.objects.filter(pk=subscription.pk).update(status=status)
        return status


def _record_transaction(subscription, item, environment):
    if not isinstance(item, dict):
        raise PayPalError("PayPal subscription transaction is invalid.")
    transaction_id = _identifier(item.get("id"))
    status = item.get("status")
    if status in ("PENDING", "DECLINED", "FAILED"):
        return
    if status not in ("COMPLETED", "PARTIALLY_REFUNDED", "REFUNDED"):
        raise PayPalError("PayPal subscription transaction status is invalid.")
    paid_at = _time(item.get("time"))
    amounts = item.get("amount_with_breakdown")
    if not isinstance(amounts, dict) or _usd_amount(amounts.get("gross_amount")) != subscription.amount_usd:
        raise PayPalError("PayPal transaction amount does not match the subscription.")
    fee = net = None
    if status == "COMPLETED" and amounts.get("fee_amount") and amounts.get("net_amount"):
        fee, net = _usd_amount(amounts["fee_amount"]), _usd_amount(amounts["net_amount"])
        if fee + net != subscription.amount_usd:
            raise PayPalError("PayPal transaction totals do not match.")
    campaign = Campaign.objects.filter(year=timezone.localtime(paid_at).year).first()
    payment, created = Payment.objects.get_or_create(
        paypal_id=transaction_id,
        defaults={
            "campaign": campaign, "user": subscription.user, "subscription": subscription,
            "environment": environment,
            "gross_usd": subscription.amount_usd, "fee_usd": fee, "net_usd": net,
            "status": Payment.REVERSED if status == "REFUNDED" else Payment.COMPLETED, "paid_at": paid_at,
        },
    )
    if not created and payment.subscription_id != subscription.pk:
        raise PayPalError("PayPal transaction is associated with another donation.")
    if not created and (payment.gross_usd != subscription.amount_usd or payment.paid_at != paid_at):
        raise PayPalError("PayPal transaction details changed unexpectedly.")
    if not created and payment.net_usd is not None and net is not None and payment.net_usd != net:
        raise PayPalError("PayPal transaction net amount changed unexpectedly.")
    if not created and payment.net_usd is None and net is not None:
        Payment.objects.filter(pk=payment.pk, net_usd__isnull=True).update(fee_usd=fee, net_usd=net)
    if status == "REFUNDED":
        Payment.objects.filter(pk=payment.pk).update(status=Payment.REVERSED)
    elif status == "PARTIALLY_REFUNDED":
        adjustment, created = PaymentAdjustment.objects.get_or_create(
            paypal_id="partial-" + hashlib.sha256(transaction_id.encode("ascii")).hexdigest(),
            defaults={"payment": payment, "occurred_at": timezone.now()},
        )
        if not created and adjustment.payment_id != payment.pk:
            raise PayPalError("PayPal adjustment is associated with another donation.")


def reconcile(subscription_id, start, end, expected_transaction=None):
    if timezone.is_naive(start) or timezone.is_naive(end) or end <= start or end - start > timedelta(days=31):
        raise PayPalError("Choose a history range of at most 31 days.")
    try:
        order = DonationOrder.objects.get(subscription_id=subscription_id)
    except DonationOrder.DoesNotExist as exc:
        raise PayPalError("The subscription is not associated with a donation.") from exc
    response = checkout.paypal_client(order).subscription_transactions(
        order.subscription.paypal_id, start.isoformat(), end.isoformat(),
    )
    transactions = response.get("transactions")
    links = response.get("links", [])
    pages = response.get("total_pages", 1)
    if (not isinstance(transactions, list) or not isinstance(links, list)
            or not isinstance(pages, int) or pages > 1
            or any(isinstance(link, dict) and link.get("rel") == "next" for link in links)):
        raise PayPalError("PayPal returned an incomplete transaction history. Use a smaller time range.")
    if expected_transaction is not None and not any(
        isinstance(item, dict) and item.get("id") == expected_transaction for item in transactions
    ):
        raise PayPalError("The PayPal transaction is not yet available in history.")
    with transaction.atomic():
        subscription = Subscription.objects.select_for_update().get(pk=subscription_id)
        for item in transactions:
            _record_transaction(subscription, item, order.environment)
    return len(transactions)
