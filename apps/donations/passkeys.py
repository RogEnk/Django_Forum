import time
from datetime import timedelta
from functools import wraps
from urllib.parse import urlsplit

from django.contrib import messages
from django.contrib.auth.hashers import check_password
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import redirect
from django.utils import timezone
from webauthn import generate_authentication_options, generate_registration_options
from webauthn.helpers import options_to_json
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor, UserVerificationRequirement,
)

from .models import DonationAdministrator, PasskeyChallenge


CHALLENGE_SECONDS = 300
VERIFIED_SECONDS = 300


def administrator(request):
    if not request.user.is_authenticated or not request.user.is_active or not request.user.is_staff:
        raise PermissionDenied
    try:
        return DonationAdministrator.objects.get(user=request.user, enabled=True)
    except DonationAdministrator.DoesNotExist as exc:
        raise PermissionDenied from exc


def verified(request, admin):
    proof = request.session.get("donation_verified", {})
    return (
        proof.get("user") == admin.user_id
        and proof.get("version") == admin.version
        and 0 <= time.time() - proof.get("at", 0) <= VERIFIED_SECONDS
    )


def require_verified(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        admin = administrator(request)
        origin(request)
        if not verified(request, admin):
            messages.warning(request, "Verify your donation passkey again. Any unsaved changes must be re-entered.")
            return redirect("donations:access")
        return view(request, *args, **kwargs)
    return wrapped


def origin(request):
    parts = urlsplit(request.build_absolute_uri("/"))
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname == "localhost"):
        raise PermissionDenied("Passkeys require HTTPS.")
    if not parts.hostname:
        raise PermissionDenied("Invalid passkey origin.")
    return parts.hostname, f"{parts.scheme}://{parts.netloc}"


def _remember_challenge(request, admin, kind, challenge):
    if not request.session.session_key:
        request.session.create()
    entry = PasskeyChallenge.objects.create(
        administrator=admin, session_key=request.session.session_key, kind=kind, challenge=challenge,
        expires_at=timezone.now() + timedelta(seconds=CHALLENGE_SECONDS),
    )
    request.session["donation_challenge"] = entry.pk


def consume_challenge(request, admin, kind):
    challenge_id = request.session.pop("donation_challenge", None)
    candidates = PasskeyChallenge.objects.filter(
        pk=challenge_id, administrator=admin, session_key=request.session.session_key, kind=kind,
        consumed_at__isnull=True, expires_at__gt=timezone.now(),
    )
    with transaction.atomic():
        challenge = candidates.first()
        if not challenge or candidates.update(consumed_at=timezone.now()) != 1:
            raise PermissionDenied("The passkey challenge has expired or was already used.")
    return bytes(challenge.challenge)


def registration_options(request, admin, token):
    rp_id, _ = origin(request)
    if not verified(request, admin):
        with transaction.atomic():
            locked = DonationAdministrator.objects.select_for_update().get(pk=admin.pk, enabled=True)
            if (
                not locked.enrollment_hash
                or not locked.enrollment_expires_at
                or locked.enrollment_expires_at <= timezone.now()
                or not check_password(token, locked.enrollment_hash)
            ):
                raise PermissionDenied("The enrollment code is invalid or expired.")
            locked.enrollment_hash = ""
            locked.enrollment_expires_at = None
            locked.save(update_fields=["enrollment_hash", "enrollment_expires_at"])
        request.session["donation_enrollment"] = {"user": admin.user_id, "version": admin.version, "at": time.time()}
    else:
        request.session["donation_enrollment"] = {"user": admin.user_id, "version": admin.version, "at": time.time()}
    options = generate_registration_options(
        rp_id=rp_id,
        rp_name="Forum donations administration",
        user_id=str(admin.user_id).encode(),
        user_name=admin.user.username,
        authenticator_selection=AuthenticatorSelectionCriteria(user_verification=UserVerificationRequirement.REQUIRED),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=bytes(k.credential_id)) for k in admin.passkeys.all()],
    )
    _remember_challenge(request, admin, "register", options.challenge)
    return options_to_json(options)


def authentication_options(request, admin):
    rp_id, _ = origin(request)
    credentials = [PublicKeyCredentialDescriptor(id=bytes(k.credential_id)) for k in admin.passkeys.all()]
    if not credentials:
        raise PermissionDenied("Enroll a passkey first.")
    options = generate_authentication_options(
        rp_id=rp_id, allow_credentials=credentials, user_verification=UserVerificationRequirement.REQUIRED,
    )
    _remember_challenge(request, admin, "authenticate", options.challenge)
    return options_to_json(options)
