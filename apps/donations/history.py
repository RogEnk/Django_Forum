"""Bring donations made before this forum (or outside it) into the ledger.

Two sources, which work together:

- IPB's "donate" app (the ``donations`` import step): one row per donation,
  with the member who gave it and PayPal's transaction ID. It doesn't record
  recurring subscription payments, and its foreign-currency amounts aren't in
  USD, so on its own it is incomplete.
- PayPal's transaction history (``manage.py donation_import_paypal``): every
  payment the PayPal account received, including subscription payments, with
  PayPal's own fees. It says nothing about forum members.

Both key payments by PayPal's transaction ID, so running both never counts a
payment twice: the PayPal history fills in exact USD amounts and fees on the
payments IPB imported, and IPB's member link is kept.
"""
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone as dt_timezone
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import Campaign, Payment, PaymentAdjustment
from .paypal import IDENTIFIER, PayPalError

CENT = Decimal("0.01")

# PayPal transaction event codes counted as donations received.
PAYMENT_CODES = {
    "T0000": "General payment",
    "T0002": "Subscription payment",
    "T0006": "Express Checkout payment",
    "T0007": "Website payment",
    "T0011": "Mobile payment",
    "T0013": "Donation payment",
}
# Names for the left-out list, so it's clear what was skipped.
OTHER_CODES = {
    "T0001": "MassPay payment", "T0003": "pre-approved/billing agreement payment",
    "T0004": "eBay payment", "T0005": "direct credit card payment", "T0300": "bank funding",
    "T0400": "withdrawal to bank", "T0700": "debit card purchase", "T1900": "account correction",
    "T2000": "hold", "T2100": "hold", "T9700": "account receivable",
}
# Money taken back from a payment: refunds, reversals and chargebacks.
ADJUSTMENT_PREFIXES = ("T11", "T12")
CONVERSION_CODES = ("T0200", "T0201", "T0202")
# The API allows 31 days per request; stay a day under to be safe.
WINDOW = timedelta(days=30)


def campaign_for(paid_at):
    return Campaign.objects.filter(year=timezone.localtime(paid_at).year).first()


def _money(data):
    if not isinstance(data, dict):
        return None, None
    try:
        value = Decimal(str(data.get("value")))
    except ArithmeticError:
        return None, None
    if not value.is_finite():
        return None, None
    return data.get("currency_code"), value


@dataclass
class HistoryPayment:
    paypal_id: str
    code: str
    paid_at: datetime
    gross_usd: Decimal
    fee_usd: Decimal
    net_usd: Decimal
    subscription_id: str = ""
    note: str = ""


@dataclass
class HistoryAdjustment:
    paypal_id: str
    code: str
    payment_id: str
    amount_usd: Decimal
    occurred_at: datetime


@dataclass
class History:
    payments: list = field(default_factory=list)
    adjustments: list = field(default_factory=list)
    skipped: dict = field(default_factory=dict)

    def skip(self, reason):
        self.skipped[reason] = self.skipped.get(reason, 0) + 1


def fetch(client, start, end, codes=PAYMENT_CODES, out=None):
    """Read PayPal's transaction history between two aware datetimes."""
    rows = []
    window_start = start
    while window_start < end:
        window_end = min(window_start + WINDOW, end)
        page = 1
        while True:
            data = client.search_transactions(
                window_start.astimezone(dt_timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                window_end.astimezone(dt_timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                page,
            )
            details = data.get("transaction_details")
            if not isinstance(details, list):
                raise PayPalError("PayPal returned an invalid transaction history.")
            rows.extend(item.get("transaction_info") for item in details if isinstance(item, dict))
            pages = data.get("total_pages")
            if not isinstance(pages, int) or page >= pages:
                break
            page += 1
        if out:
            out(f"  {window_start:%Y-%m-%d} to {window_end:%Y-%m-%d}: {len(rows)} transaction(s) so far")
        window_start = window_end
    return classify(rows, codes)


def classify(rows, codes=PAYMENT_CODES):
    """Sort PayPal transaction rows into donations, adjustments and the rest."""
    history = History()
    conversions = {}
    for info in rows:
        if not isinstance(info, dict):
            continue
        code = info.get("transaction_event_code") or ""
        reference = info.get("paypal_reference_id") or ""
        currency, value = _money(info.get("transaction_amount"))
        if code in CONVERSION_CODES and reference and currency == "USD" and value and value > 0:
            conversions[reference] = conversions.get(reference, Decimal("0")) + value
    for info in rows:
        if not isinstance(info, dict):
            continue
        code = info.get("transaction_event_code") or ""
        transaction_id = info.get("transaction_id") or ""
        if code in CONVERSION_CODES:
            continue
        if info.get("transaction_status") != "S":
            history.skip(f"not completed (status {info.get('transaction_status') or '?'}, {code})")
            continue
        if not IDENTIFIER.fullmatch(transaction_id):
            history.skip("no transaction ID")
            continue
        currency, amount = _money(info.get("transaction_amount"))
        fee_currency, fee = _money(info.get("fee_amount"))
        fee = fee or Decimal("0")
        try:
            when = parse_datetime(info.get("transaction_initiation_date") or "")
        except ValueError:
            when = None
        if when is None or timezone.is_naive(when):
            history.skip("no valid date")
            continue
        reference = info.get("paypal_reference_id") or ""
        if code in codes and amount is not None and amount > 0:
            # PayPal reports the fee as a negative amount.
            fee = -fee if fee < 0 else fee
            if currency == "USD":
                gross, net, note = amount, amount - fee, ""
            elif transaction_id in conversions and amount - fee > 0:
                # Received in another currency and converted to USD: the
                # conversion gives the exact USD received; the USD gross is
                # worked out at the same rate.
                net = conversions[transaction_id].quantize(CENT)
                gross = (net * amount / (amount - fee)).quantize(CENT, ROUND_HALF_UP)
                fee, note = gross - net, f"{amount} {currency} converted to USD"
            else:
                history.skip(f"received in {currency} and not converted to USD")
                continue
            if fee < 0 or net <= 0:
                history.skip("amounts don't add up")
                continue
            history.payments.append(HistoryPayment(
                paypal_id=transaction_id, code=code, paid_at=when, gross_usd=gross, fee_usd=fee,
                net_usd=net, note=note,
                # Subscriptions made with PayPal's older buttons (as the old
                # forum's were) aren't always typed "SUB", but their profile
                # IDs start with "I-".
                subscription_id=reference if (
                    info.get("paypal_reference_id_type") == "SUB" or reference.startswith("I-")
                ) else "",
            ))
        elif code.startswith(ADJUSTMENT_PREFIXES) and reference and amount is not None:
            if currency != "USD" or (fee and fee_currency != "USD"):
                history.skip(f"{code} in {currency}")
                continue
            # The amount taken back is negative; a refunded fee is positive.
            debit = amount + fee
            if debit > 0:
                history.skip(f"{code} that adds money")
                continue
            history.adjustments.append(HistoryAdjustment(
                paypal_id=transaction_id, code=code, payment_id=reference, amount_usd=debit, occurred_at=when,
            ))
        else:
            direction = "money out" if amount is not None and amount < 0 else "money in"
            name = PAYMENT_CODES.get(code) or OTHER_CODES.get(code) or "other"
            history.skip(f"{direction}: {code or '?'} {name}")
    return history


def apply(history, environment):
    """Record the history. Returns counts of what changed; safe to re-run."""
    counts = {"added": 0, "updated": 0, "unchanged": 0, "adjustments": 0, "adjustments skipped": 0}
    with transaction.atomic():
        for item in history.payments:
            payment = Payment.objects.select_for_update().filter(paypal_id=item.paypal_id).first()
            if payment is None:
                Payment.objects.create(
                    paypal_id=item.paypal_id, environment=environment, source=Payment.PAYPAL_HISTORY,
                    campaign=campaign_for(item.paid_at), gross_usd=item.gross_usd, fee_usd=item.fee_usd,
                    net_usd=item.net_usd, status=Payment.COMPLETED, paid_at=item.paid_at,
                    paypal_subscription_id=item.subscription_id,
                )
                counts["added"] += 1
            elif payment.source == Payment.IPB or (
                payment.source == Payment.PAYPAL_HISTORY and payment.net_usd != item.net_usd
            ):
                # PayPal's figures are exact; IPB's are in the donor's currency.
                Payment.objects.filter(pk=payment.pk).update(
                    gross_usd=item.gross_usd, fee_usd=item.fee_usd, net_usd=item.net_usd,
                    paid_at=item.paid_at, paypal_subscription_id=item.subscription_id,
                    campaign=payment.campaign or campaign_for(item.paid_at),
                )
                counts["updated"] += 1
            else:
                # Recorded by the donations page itself: its webhooks are the record.
                counts["unchanged"] += 1
        for item in history.adjustments:
            payment = Payment.objects.filter(paypal_id=item.payment_id).exclude(source=Payment.CHECKOUT).first()
            if payment is None:
                counts["adjustments skipped"] += 1
                continue
            _, created = PaymentAdjustment.objects.get_or_create(
                paypal_id=item.paypal_id,
                defaults={"payment": payment, "amount_usd": item.amount_usd, "occurred_at": item.occurred_at},
            )
            counts["adjustments"] += int(created)
    return counts


def year_start(year):
    return timezone.make_aware(datetime.combine(datetime(year, 1, 1).date(), time.min))
