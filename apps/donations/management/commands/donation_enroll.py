import logging
import secrets
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.donations.models import DonationAdministrator

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Authorize one named staff account to enroll a donation administration passkey."

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--revoke-passkeys", action="store_true")

    def handle(self, *args, **options):
        try:
            user = get_user_model().objects.get(username=options["username"], is_active=True, is_staff=True)
        except get_user_model().DoesNotExist as exc:
            raise CommandError("No active staff account has that username.") from exc
        token = secrets.token_urlsafe(32)
        with transaction.atomic():
            admin, _ = DonationAdministrator.objects.select_for_update().get_or_create(user=user)
            admin.enabled = True
            admin.version += 1
            admin.enrollment_hash = make_password(token)
            admin.enrollment_expires_at = timezone.now() + timedelta(minutes=15)
            admin.save()
            if options["revoke_passkeys"]:
                admin.passkeys.all().delete()
        log.info("Donation enrollment authorized for user_id=%s revoked_passkeys=%s",
                 user.pk, options["revoke_passkeys"])
        self.stdout.write("Give this one-time code to the named administrator through a secure channel.")
        self.stdout.write("It expires in 15 minutes. Do not put it in tickets or logs.")
        self.stdout.write(token)
