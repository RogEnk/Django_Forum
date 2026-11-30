import hashlib
import secrets
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from .models import Campaign, DonationOrder, DonationSettings, Payment, Subscription
from .paypal import PayPalError, PayPal, _identifier, approval_link, verified_capture


def session_hash(request, create=False):
    token = request.session.get("donation_session")
    if not token and create:
        token = secrets.token_urlsafe(32)
        request.session["donation_session"] = token
    if not isinstance(token, str):
        raise PermissionDenied("This donation belongs to another session.")
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def owns_order(request, order):
    if not secrets.compare_digest(order.session_hash, session_hash(request)):
        raise PermissionDenied("This donation belongs to another session.")


def paypal_client(order=None, require_enabled=False):
    config = DonationSettings.objects.filter(pk=1).first()
    if not config or (require_enabled and not config.checkout_enabled):
        raise PayPalError("Donations are not enabled.", log_reason="checkout_unavailable")
    if order is not None and (config.client_id != order.client_id or config.mode != order.environment):
        raise PayPalError("The PayPal account no longer matches this donation.")
    return PayPal(config)


def start_order(order_id, return_url, cancel_url):
    with transaction.atomic():
        order = DonationOrder.objects.select_for_update().get(pk=order_id)
        if order.payment_id:
            raise PayPalError("This donation has already been completed.")
        if order.paypal_order_id or order.subscription_id:
            return approval_link({"links": [{"rel": "approve", "href": order.approval_url}]}, order.environment)
        if timezone.now() - order.created_at > timedelta(hours=1):
            raise PayPalError("This donation request has expired. Start a new donation.")
        client = paypal_client(order, require_enabled=True)
        if order.monthly:
            response = client.create_subscription(
                order.plan_id, order.amount_usd, str(order.pk), str(order.pk), return_url, cancel_url,
            )
            subscription = Subscription.objects.create(
                paypal_id=_identifier(response.get("id")), user=order.user,
                plan_id=order.plan_id, amount_usd=order.amount_usd,
            )
            order.subscription = subscription
        else:
            response = client.create_order(
                order.amount_usd, str(order.pk), str(order.pk), return_url, cancel_url,
            )
            order.paypal_order_id = _identifier(response.get("id"))
        order.approval_url = approval_link(response, order.environment)
        order.save(update_fields=["paypal_order_id", "subscription", "approval_url"])
        return order.approval_url


def complete_order(order_id, capture):
    with transaction.atomic():
        order = DonationOrder.objects.select_for_update().get(pk=order_id)
        if order.payment_id:
            return order.payment
        if order.monthly:
            raise PayPalError("Monthly subscriptions cannot be captured as one-time payments.")
        if not order.paypal_order_id:
            raise PayPalError("This donation has no PayPal order.")
        client = paypal_client(order)
        if capture:
            response = client.capture_order(order.paypal_order_id, f"{order.pk}-capture")
        else:
            response = client.get_order(order.paypal_order_id)
        verified = verified_capture(response, order.paypal_order_id, order.amount_usd, str(order.pk))
        year = timezone.localtime(verified["paid_at"]).year
        campaign = Campaign.objects.filter(year=year).first()
        payment, created = Payment.objects.get_or_create(
            paypal_id=verified["id"],
            defaults={
                "campaign": campaign, "user": order.user, "environment": order.environment, "gross_usd": verified["gross_usd"],
                "fee_usd": verified["fee_usd"], "net_usd": verified["net_usd"],
                "status": Payment.COMPLETED, "paid_at": verified["paid_at"],
            },
        )
        if not created:
            raise PayPalError("The PayPal capture is already associated with another donation.")
        order.payment = payment
        order.save(update_fields=["payment"])
        return payment
