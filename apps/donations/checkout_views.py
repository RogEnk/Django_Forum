import json
import hashlib
import logging
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import checkout, passkeys, subscriptions
from .forms import DonationForm
from .models import Campaign, DonationOrder, DonationSettings, Payment, PaymentAdjustment, WebhookIssue
from .money import gross_for_net
from .paypal import PayPalError, WebhookVerificationError, _identifier, refund_capture_id, verified_refund


log = logging.getLogger(__name__)


def _order(request, order_id):
    order = get_object_or_404(DonationOrder, pk=order_id)
    checkout.owns_order(request, order)
    return order


@never_cache
def index(request):
    config = DonationSettings.objects.filter(pk=1).first()
    enabled = bool(config and config.checkout_enabled)
    form = DonationForm(request.POST if request.method == "POST" else None,
                        allow_fee_coverage=bool(enabled and config.fee_coverage_enabled),
                        authenticated=request.user.is_authenticated,
                        allow_monthly=bool(enabled and config.monthly_plan_id))
    if request.method == "POST":
        if not enabled:
            raise PermissionDenied("Donations are not enabled.")
        passkeys.origin(request)
        valid = form.is_valid()
        if request.POST.get("monthly") and "monthly" not in form.fields:
            form.add_error(None, "Monthly donations are not available.")
        if request.POST.get("cover_fees") and "cover_fees" not in form.fields:
            form.add_error(None, "Fee coverage is not available.")
        if valid and not form.errors:
            amount = form.cleaned_data["amount_usd"]
            if form.cleaned_data.get("cover_fees"):
                try:
                    amount = gross_for_net(amount, config.fee_rate, config.fee_fixed_usd)
                    if amount >= Decimal("10000000000"):
                        raise ValidationError("The estimated charge is too large.")
                except ValidationError as exc:
                    form.add_error("amount_usd", exc)
            if not form.errors:
                order = DonationOrder.objects.create(
                    session_hash=checkout.session_hash(request, create=True),
                    user=request.user if request.user.is_authenticated and not form.cleaned_data.get("anonymous") else None,
                    amount_usd=amount, client_id=config.client_id, environment=config.mode, monthly=form.cleaned_data.get("monthly", False),
                    plan_id=config.monthly_plan_id if form.cleaned_data.get("monthly") else "",
                )
                return redirect("donations:review", order_id=order.pk)
    sandbox = bool(config and config.mode == DonationSettings.SANDBOX)
    # Sandbox progress is test money, so only staff see it; live progress is public.
    preview = bool(enabled and (not sandbox or (request.user.is_active and request.user.is_staff)))
    return render(request, "donations/index.html", {
        "form": form, "enabled": enabled, "preview": preview, "sandbox": sandbox,
        "campaigns": Campaign.objects.all() if preview else [],
        "monthly_presets": [value.strip() for value in config.monthly_presets.split(",") if value.strip()]
        if enabled and config.monthly_plan_id else [],
    })


@never_cache
def review(request, order_id):
    passkeys.origin(request)
    return render(request, "donations/review.html", {"order": _order(request, order_id)})


@never_cache
@require_POST
def start(request, order_id):
    passkeys.origin(request)
    order = _order(request, order_id)
    try:
        url = checkout.start_order(
            order.pk,
            request.build_absolute_uri(reverse("donations:return", args=[order.pk])),
            request.build_absolute_uri(reverse("donations:cancel", args=[order.pk])),
        )
    except PayPalError:
        log.warning("PayPal order creation failed for order_id=%s", order.pk)
        return render(request, "donations/review.html", {"order": order, "error": True}, status=503)
    return redirect(url)


@never_cache
def payment_return(request, order_id):
    passkeys.origin(request)
    return render(request, "donations/return.html", {"order": _order(request, order_id)})


@never_cache
def cancel(request, order_id):
    passkeys.origin(request)
    return render(request, "donations/cancel.html", {"order": _order(request, order_id)})


@never_cache
@require_POST
def complete(request, order_id):
    passkeys.origin(request)
    order = _order(request, order_id)
    try:
        if order.monthly:
            subscriptions.refresh(order.pk)
        else:
            checkout.complete_order(order.pk, capture=True)
    except PayPalError:
        log.warning("PayPal capture failed for order_id=%s", order.pk)
        return render(request, "donations/return.html", {"order": order, "error": True}, status=503)
    return redirect("donations:return", order_id=order.pk)


def _webhook_order(event):
    resource = event.get("resource")
    if not isinstance(resource, dict):
        raise PayPalError("PayPal event has no resource.")
    event_type = event.get("event_type")
    if isinstance(event_type, str) and event_type.startswith("BILLING.SUBSCRIPTION."):
        subscription_id = _identifier(resource.get("id"))
        try:
            order = DonationOrder.objects.get(subscription__paypal_id=subscription_id)
        except DonationOrder.DoesNotExist as exc:
            raise PayPalError("The subscription is not yet known.") from exc
        subscriptions.refresh(order.pk)
        return
    if event_type == "PAYMENT.SALE.COMPLETED":
        subscription_id = _identifier(resource.get("billing_agreement_id"))
        transaction_id = _identifier(resource.get("id"))
        when = subscriptions._time(resource.get("create_time"))
        try:
            order = DonationOrder.objects.get(subscription__paypal_id=subscription_id)
        except DonationOrder.DoesNotExist:
            # Not a subscription made on the donations page (those are saved
            # before PayPal is even opened), so it's an older one, such as
            # from the previous forum software. The PayPal history import
            # (manage.py donation_import_paypal) records those payments.
            log.info("PayPal payment for a subscription not made here: %s", transaction_id)
            return
        subscriptions.reconcile(order.subscription_id, when - timedelta(days=1), when + timedelta(days=1),
                                expected_transaction=transaction_id)
        return
    if isinstance(event_type, str) and event_type.startswith("CUSTOMER.DISPUTE."):
        dispute_id = resource.get("dispute_id")
        disputed = resource.get("disputed_transactions")
        if not isinstance(dispute_id, str) or not dispute_id or not isinstance(disputed, list) or not disputed:
            raise PayPalError("PayPal dispute details are incomplete.")
        for item in disputed:
            capture_id = _identifier(item.get("seller_transaction_id") if isinstance(item, dict) else None)
            try:
                payment = Payment.objects.get(paypal_id=capture_id)
            except Payment.DoesNotExist as exc:
                raise PayPalError("A disputed payment is not yet known.") from exc
            reference = hashlib.sha256(f"{dispute_id}:{capture_id}".encode("utf-8")).hexdigest()
            PaymentAdjustment.objects.get_or_create(
                paypal_id=f"dispute-{reference}", defaults={"payment": payment, "occurred_at": timezone.now()},
            )
        return
    if event_type in ("PAYMENT.SALE.REFUNDED", "PAYMENT.SALE.REVERSED"):
        sale_id = _identifier(resource.get("sale_id") or (
            resource.get("id") if event_type == "PAYMENT.SALE.REVERSED" else None
        ))
        try:
            # Subscription payments made here, or imported ones (older subscriptions).
            payment = Payment.objects.get(
                Q(subscription__isnull=False) | ~Q(source=Payment.CHECKOUT), paypal_id=sale_id,
            )
        except Payment.DoesNotExist as exc:
            raise PayPalError("The original subscription transaction is not yet known.") from exc
        if event_type == "PAYMENT.SALE.REVERSED":
            Payment.objects.filter(pk=payment.pk).update(status=Payment.REVERSED)
        else:
            refund_id = _identifier(resource.get("id"))
            reference = hashlib.sha256(refund_id.encode("ascii")).hexdigest()
            adjustment, created = PaymentAdjustment.objects.get_or_create(
                paypal_id=f"sale-refund-{reference}", defaults={"payment": payment, "occurred_at": timezone.now()},
            )
            if not created and adjustment.payment_id != payment.pk:
                raise PayPalError("The refund is associated with another transaction.")
        return
    if event_type == "CHECKOUT.ORDER.APPROVED":
        paypal_order_id = _identifier(resource.get("id"))
        capture = True
    elif event_type == "PAYMENT.CAPTURE.COMPLETED":
        details = resource.get("supplementary_data")
        related = details.get("related_ids") if isinstance(details, dict) else None
        paypal_order_id = _identifier(related.get("order_id") if isinstance(related, dict) else None)
        capture = False
    elif event_type in ("PAYMENT.CAPTURE.REFUNDED", "PAYMENT.CAPTURE.REVERSED"):
        if event_type == "PAYMENT.CAPTURE.REFUNDED":
            details = resource.get("supplementary_data")
            related = details.get("related_ids") if isinstance(details, dict) else None
            refund_id = _identifier(resource.get("id"))
            environment = DonationSettings.objects.values_list("mode", flat=True).get(pk=1)
            refund = checkout.paypal_client().get_refund(refund_id)
            linked_capture = refund_capture_id(refund, environment)
            event_capture = related.get("capture_id") if isinstance(related, dict) else None
            capture_id = _identifier(event_capture if event_capture is not None else linked_capture)
            if linked_capture is not None and linked_capture != capture_id:
                raise PayPalError("PayPal refund does not match the capture.")
        else:
            capture_id = _identifier(resource.get("id"))
        try:
            payment = Payment.objects.get(paypal_id=capture_id)
        except Payment.DoesNotExist as exc:
            raise PayPalError("The original capture is not yet known.") from exc
        if event_type == "PAYMENT.CAPTURE.REVERSED":
            Payment.objects.filter(pk=payment.pk).update(status=Payment.REVERSED)
        else:
            debit = verified_refund(refund, refund_id, capture_id, payment.gross_usd, environment)
            with transaction.atomic():
                adjustment, created = PaymentAdjustment.objects.select_for_update().get_or_create(
                    paypal_id=refund_id, defaults={"payment": payment, "amount_usd": debit, "occurred_at": timezone.now()},
                )
                if not created and adjustment.payment_id != payment.pk:
                    raise PayPalError("The refund is associated with another capture.")
                if not created and adjustment.amount_usd is None and debit is not None:
                    adjustment.amount_usd = debit
                    adjustment.save(update_fields=["amount_usd"])
                elif not created and debit is not None and adjustment.amount_usd != debit:
                    raise PayPalError("The verified refund amount changed unexpectedly.")
        return
    else:
        if isinstance(event_type, str) and event_type.startswith(("PAYMENT.CAPTURE.", "PAYMENT.SALE.")):
            if event_type not in ("PAYMENT.CAPTURE.PENDING", "PAYMENT.CAPTURE.DENIED",
                                  "PAYMENT.SALE.PENDING", "PAYMENT.SALE.DENIED"):
                raise PayPalError("This financial event requires reconciliation.")
        return
    try:
        order = DonationOrder.objects.get(paypal_order_id=paypal_order_id)
    except DonationOrder.DoesNotExist as exc:
        raise PayPalError("The PayPal order is not yet known.") from exc
    checkout.complete_order(order.pk, capture=capture)


@csrf_exempt
@require_POST
def webhook(request):
    verified = False
    event = {}
    event_id = None
    try:
        if len(request.body) > 1024 * 1024:
            return HttpResponse(status=413)
        event = json.loads(request.body)
        if not isinstance(event, dict) or not isinstance(event.get("event_type"), str):
            return HttpResponse(status=400)
        event_id = _identifier(event.get("id"))
        checkout.paypal_client().verify_webhook(request.headers, event)
        verified = True
        _webhook_order(event)
        with transaction.atomic():
            config = DonationSettings.objects.select_for_update().get(pk=1)
            WebhookIssue.objects.filter(event_id=event_id, resolved_at__isnull=True).update(resolved_at=timezone.now())
            config.financial_review_required = WebhookIssue.objects.filter(resolved_at__isnull=True).exists()
            config.save(update_fields=["financial_review_required"])
    except (ValueError, UnicodeDecodeError, WebhookVerificationError):
        return HttpResponse(status=400)
    except PayPalError as exc:
        event_type = event.get("event_type")
        if verified and isinstance(event_type, str) and (
            event_type.startswith("PAYMENT.") or event_type.startswith("CUSTOMER.DISPUTE.")
        ):
            with transaction.atomic():
                config = DonationSettings.objects.select_for_update().get(pk=1)
                WebhookIssue.objects.update_or_create(
                    event_id=event_id, defaults={"event_type": event_type[:100], "resolved_at": None},
                )
                config.financial_review_required = True
                config.save(update_fields=["financial_review_required"])
        log.warning(
            "PayPal webhook failed: phase=%s reason=%s",
            "processing" if verified else "verification", exc.log_reason,
        )
        return HttpResponse(status=503)
    return HttpResponse(status=204)
