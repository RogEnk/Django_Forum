"""Email confirmation links for new accounts."""

from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from apps.pages import site_settings

from .models import User


class ConfirmationTokenGenerator(PasswordResetTokenGenerator):
    key_salt = "apps.accounts.confirmation"

    def _make_hash_value(self, user, timestamp):
        # Changes once the account is active, so each link works only once.
        return f"{user.pk}{user.password}{user.email}{user.is_active}{timestamp}"


tokens = ConfirmationTokenGenerator()


def send(request, user):
    site = site_settings.get()
    context = {
        "user": user,
        "SITE_NAME": site.SITE_NAME,
        "link": request.build_absolute_uri(
            f"{_confirm_path()}{urlsafe_base64_encode(force_bytes(user.pk))}/{tokens.make_token(user)}/"
        ),
    }
    send_mail(
        render_to_string("accounts/confirm_email_subject.txt", context).strip(),
        render_to_string("accounts/confirm_email.txt", context),
        site.DEFAULT_FROM_EMAIL,
        [user.email],
    )


def _confirm_path():
    from django.urls import reverse

    return reverse("accounts:confirm_email", args=["x", "y"]).removesuffix("x/y/")


def user_for(uidb64, token):
    """The inactive account this link confirms, or None if the link isn't valid."""
    try:
        pk = urlsafe_base64_decode(uidb64).decode()
        user = User.objects.get(pk=pk, is_active=False)
    except (ValueError, TypeError, OverflowError, User.DoesNotExist):
        return None
    return user if tokens.check_token(user, token) else None
