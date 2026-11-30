import binascii
import json
import logging
import time
from datetime import datetime, time as day_time, timedelta

from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST
from webauthn import verify_authentication_response, verify_registration_response
from webauthn.helpers import base64url_to_bytes
from webauthn.helpers.exceptions import WebAuthnException

from . import passkeys
from .forms import CampaignForm, DonationSettingsForm, SubscriptionHistoryForm
from .models import Campaign, DonationPasskey, DonationSettings, Payment, Subscription, WebhookIssue
from .paypal import PayPalError, PayPal
from .secrets import encrypt
from . import subscriptions


log = logging.getLogger(__name__)


@never_cache
def access(request):
    admin = passkeys.administrator(request)
    passkeys.origin(request)
    return render(request, "donations/access.html", {
        "has_passkeys": admin.passkeys.exists(),
        "verified": passkeys.verified(request, admin),
    })


def _json(request):
    try:
        body = json.loads(request.body)
    except (ValueError, UnicodeDecodeError) as exc:
        raise PermissionDenied("Invalid request.") from exc
    if not isinstance(body, dict):
        raise PermissionDenied("Invalid request.")
    return body


@never_cache
@require_POST
def registration_options(request):
    admin = passkeys.administrator(request)
    data = _json(request)
    token = data.get("token", "")
    if not isinstance(token, str) or len(token) > 256:
        raise PermissionDenied("Invalid enrollment code.")
    options = passkeys.registration_options(request, admin, token)
    return HttpResponse(options, content_type="application/json")


@never_cache
@require_POST
def registration_finish(request):
    admin = passkeys.administrator(request)
    grant = request.session.pop("donation_enrollment", {})
    if (
        grant.get("user") != admin.user_id or grant.get("version") != admin.version
        or not 0 <= time.time() - grant.get("at", 0) <= passkeys.CHALLENGE_SECONDS
    ):
        raise PermissionDenied("Enrollment authorization expired.")
    challenge = passkeys.consume_challenge(request, admin, "register")
    rp_id, expected_origin = passkeys.origin(request)
    try:
        result = verify_registration_response(
            credential=_json(request), expected_challenge=challenge, expected_rp_id=rp_id,
            expected_origin=expected_origin, require_user_verification=True,
        )
        DonationPasskey.objects.create(
            administrator=admin, credential_id=result.credential_id, public_key=result.credential_public_key,
            sign_count=result.sign_count,
        )
    except (WebAuthnException, IntegrityError) as exc:
        raise PermissionDenied("Passkey registration failed.") from exc
    log.info("Donation passkey registered for user_id=%s", admin.user_id)
    return JsonResponse({"registered": True})


@never_cache
@require_POST
def authentication_options(request):
    admin = passkeys.administrator(request)
    options = passkeys.authentication_options(request, admin)
    return HttpResponse(options, content_type="application/json")


@never_cache
@require_POST
def authentication_finish(request):
    admin = passkeys.administrator(request)
    challenge = passkeys.consume_challenge(request, admin, "authenticate")
    rp_id, expected_origin = passkeys.origin(request)
    credential = _json(request)
    try:
        identifier = credential.get("id")
        if not isinstance(identifier, str) or len(identifier) > 2048:
            raise PermissionDenied("Passkey verification failed.")
        credential_id = base64url_to_bytes(identifier)
        with transaction.atomic():
            key = DonationPasskey.objects.select_for_update().get(
                administrator=admin, credential_id=credential_id,
            )
            result = verify_authentication_response(
                credential=credential, expected_challenge=challenge, expected_rp_id=rp_id,
                expected_origin=expected_origin, credential_public_key=bytes(key.public_key),
                credential_current_sign_count=key.sign_count, require_user_verification=True,
            )
            key.sign_count = result.new_sign_count
            key.save(update_fields=["sign_count"])
    except (DonationPasskey.DoesNotExist, WebAuthnException, ValueError, binascii.Error) as exc:
        raise PermissionDenied("Passkey verification failed.") from exc
    request.session.cycle_key()
    request.session["donation_verified"] = {"user": admin.user_id, "version": admin.version, "at": time.time()}
    log.info("Donation passkey verified for user_id=%s", admin.user_id)
    return JsonResponse({"verified": True})


@never_cache
@sensitive_post_parameters("client_secret")
@passkeys.require_verified
def settings_panel(request):
    config = DonationSettings.objects.filter(pk=1).first() or DonationSettings(pk=1)
    original_mode = config.mode
    form = DonationSettingsForm(request.POST or None, instance=config)
    if request.method == "POST" and form.is_valid():
        config = form.save(commit=False)
        secret = form.cleaned_data["client_secret"]
        if secret:
            try:
                config.encrypted_secret = encrypt(secret)
            except ImproperlyConfigured:
                log.error("Donation settings could not be saved: the encryption key is unavailable.")
                form.add_error(None, "The donations encryption key is unavailable. Ask the server operator for help.")
                return render(request, "donations/settings.html", {"form": form}, status=503)
        with transaction.atomic():
            if original_mode == DonationSettings.SANDBOX and config.mode == DonationSettings.LIVE:
                # Open issues about sandbox test money must not hide live progress.
                closed = WebhookIssue.objects.filter(resolved_at__isnull=True).update(resolved_at=timezone.now())
                config.financial_review_required = False
                log.info("Switched donations to live; closed %s sandbox webhook issue(s)", closed)
            config.save()
        log.info("Donation settings changed by user_id=%s", request.user.pk)
        return render(request, "donations/settings.html", {
            "form": DonationSettingsForm(instance=config), "saved": True,
            "mode_changed": original_mode != config.mode,
        })
    return render(request, "donations/settings.html", {"form": form})


@never_cache
@passkeys.require_verified
@require_POST
def test_connection(request):
    config = DonationSettings.objects.filter(pk=1).first()
    try:
        if config is None:
            raise PayPalError("PayPal credentials are not configured.")
        PayPal(config).test_connection()
    except PayPalError:
        log.warning("PayPal connection test failed for user_id=%s", request.user.pk)
        messages.error(request, "PayPal connection failed. Check the credentials and server key.")
    else:
        log.info("PayPal %s connection test succeeded for user_id=%s", config.mode, request.user.pk)
        messages.success(
            request, f"PayPal {config.get_mode_display().lower()} authentication succeeded. "
            "Checkout and webhooks have not been tested.",
        )
    return redirect("donations:settings")


@never_cache
@passkeys.require_verified
def campaigns(request, campaign_id=None):
    campaign = get_object_or_404(Campaign, pk=campaign_id) if campaign_id is not None else None
    form = CampaignForm(request.POST if request.method == "POST" else None, instance=campaign)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        for payment in Payment.objects.filter(campaign__isnull=True, paid_at__isnull=False):
            if timezone.localtime(payment.paid_at).year == saved.year:
                Payment.objects.filter(pk=payment.pk, campaign__isnull=True).update(campaign=saved)
        log.info("Donation target changed by user_id=%s campaign_id=%s", request.user.pk, saved.pk)
        return redirect("donations:campaigns")
    return render(request, "donations/campaigns.html", {
        "form": form, "campaign": campaign, "campaigns": Campaign.objects.all(),
        "unassigned_count": Payment.objects.filter(campaign__isnull=True).count(),
        "webhook_issues": WebhookIssue.objects.filter(resolved_at__isnull=True),
    })


@never_cache
@passkeys.require_verified
def subscription_history(request, subscription_id=None):
    subscription = get_object_or_404(Subscription, pk=subscription_id) if subscription_id is not None else None
    form = SubscriptionHistoryForm(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        if subscription is None:
            raise PermissionDenied("Select a subscription.")
        if form.is_valid():
            zone = timezone.get_current_timezone()
            start = timezone.make_aware(datetime.combine(form.cleaned_data["start"], day_time.min), zone)
            end = timezone.make_aware(datetime.combine(form.cleaned_data["end"] + timedelta(days=1), day_time.min), zone)
            try:
                count = subscriptions.reconcile(subscription.pk, start, end)
            except PayPalError as exc:
                log.warning("Subscription reconciliation failed for subscription_id=%s", subscription.pk)
                form.add_error(None, str(exc))
            else:
                log.info("Subscription reconciled by user_id=%s subscription_id=%s", request.user.pk, subscription.pk)
                messages.success(request, f"Reconciled {count} PayPal transaction(s).")
                return redirect("donations:subscription_history")
    return render(request, "donations/subscriptions.html", {
        "subscriptions": Subscription.objects.order_by("-created_at"),
        "subscription": subscription, "form": form,
    })
