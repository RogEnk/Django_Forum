"""Passkeys: sign in with a fingerprint, face or device PIN instead of a password.

Members add passkeys on their Passkeys page (and the first admin right after
the setup wizard). The sign-in page then offers "Sign in with a passkey",
which lets the browser pick one, so no name needs typing.
"""

import json

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render, resolve_url
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.exceptions import InvalidAuthenticationResponse, InvalidRegistrationResponse
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from apps.pages import site_settings

from .models import Passkey

REGISTER_CHALLENGE = "passkey_register_challenge"
LOGIN_CHALLENGE = "passkey_login_challenge"
MAX_PASSKEYS = 20


def rp_id(request):
    """The "relying party": the domain passkeys belong to."""
    return settings.PASSKEY_RP_ID or request.get_host().rsplit(":", 1)[0].strip("[]")


def origin(request):
    return f"{request.scheme}://{request.get_host()}"


def _error(message, status=400):
    return JsonResponse({"error": message}, status=status)


def _body(request):
    try:
        return json.loads(request.body or b"{}")
    except ValueError:
        return {}


def _transports(passkey):
    out = []
    for name in filter(None, passkey.transports.split(",")):
        try:
            out.append(AuthenticatorTransport(name))
        except ValueError:
            pass
    return out or None


@login_required
def passkey_list(request):
    return render(request, "accounts/passkeys.html", {"passkeys": request.user.passkeys.all()})


@login_required
@require_POST
def passkey_delete(request, pk):
    passkey = get_object_or_404(Passkey, pk=pk, user=request.user)
    passkey.delete()
    messages.success(request, f"Removed {passkey}.")
    return redirect("accounts:passkeys")


@login_required
@require_POST
def register_options(request):
    user = request.user
    if user.passkeys.count() >= MAX_PASSKEYS:
        return _error("You have as many passkeys as an account can hold. Remove one first.")
    options = generate_registration_options(
        rp_id=rp_id(request),
        rp_name=site_settings.get().SITE_NAME,
        user_id=str(user.pk).encode(),
        user_name=user.email or user.username,
        user_display_name=user.username,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.PREFERRED,
        ),
        exclude_credentials=[
            PublicKeyCredentialDescriptor(id=base64url_to_bytes(p.credential_id), transports=_transports(p))
            for p in user.passkeys.all()
        ],
    )
    request.session[REGISTER_CHALLENGE] = bytes_to_base64url(options.challenge)
    return JsonResponse(json.loads(options_to_json(options)))


@login_required
@require_POST
def register_verify(request):
    challenge = request.session.pop(REGISTER_CHALLENGE, None)
    data = _body(request)
    if not challenge or not isinstance(data.get("credential"), dict):
        return _error("That took too long. Please try again.")
    try:
        verified = verify_registration_response(
            credential=data["credential"],
            expected_challenge=base64url_to_bytes(challenge),
            expected_rp_id=rp_id(request),
            expected_origin=origin(request),
        )
    except (InvalidRegistrationResponse, ValueError, KeyError, TypeError) as exc:
        return _error(f"The passkey couldn't be checked: {exc}")
    credential_id = bytes_to_base64url(verified.credential_id)
    if Passkey.objects.filter(credential_id=credential_id).exists():
        return _error("That passkey is already saved.")
    transports = data["credential"].get("response", {}).get("transports") or []
    name = str(data.get("name") or "").strip()[:100] or _default_name(request)
    Passkey.objects.create(
        user=request.user, name=name, credential_id=credential_id,
        public_key=verified.credential_public_key, sign_count=verified.sign_count,
        transports=",".join(str(t) for t in transports if isinstance(t, str))[:200],
    )
    return JsonResponse({"ok": True, "name": name})


def _default_name(request):
    agent = request.headers.get("User-Agent", "")
    for needle, label in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Mac OS", "Mac"),
                          ("Windows", "Windows"), ("Linux", "Linux")):
        if needle in agent:
            return f"Passkey on {label}"
    return "Passkey"


@require_POST
def login_options(request):
    options = generate_authentication_options(
        rp_id=rp_id(request), user_verification=UserVerificationRequirement.PREFERRED,
    )
    request.session[LOGIN_CHALLENGE] = bytes_to_base64url(options.challenge)
    return JsonResponse(json.loads(options_to_json(options)))


@require_POST
def login_verify(request):
    challenge = request.session.pop(LOGIN_CHALLENGE, None)
    data = _body(request)
    credential = data.get("credential")
    if not challenge or not isinstance(credential, dict):
        return _error("That took too long. Please try again.")
    passkey = Passkey.objects.select_related("user").filter(credential_id=str(credential.get("id", ""))).first()
    if passkey is None:
        return _error("This forum doesn't know that passkey. Sign in with your password, then add it again.")
    try:
        verified = verify_authentication_response(
            credential=credential,
            expected_challenge=base64url_to_bytes(challenge),
            expected_rp_id=rp_id(request),
            expected_origin=origin(request),
            credential_public_key=bytes(passkey.public_key),
            credential_current_sign_count=passkey.sign_count,
        )
    except (InvalidAuthenticationResponse, ValueError, KeyError, TypeError):
        return _error("That passkey couldn't be checked. Please try again.")
    user = passkey.user
    if not user.is_active:
        return _error("This account isn't active yet. Confirm your email address first.", status=403)
    passkey.sign_count = verified.new_sign_count
    passkey.last_used_at = timezone.now()
    passkey.save(update_fields=["sign_count", "last_used_at"])
    login(request, user, backend=settings.AUTHENTICATION_BACKENDS[0])
    target = str(data.get("next") or "")
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        target = resolve_url(settings.LOGIN_REDIRECT_URL)
    return JsonResponse({"ok": True, "redirect": target})
