import logging

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.donations.models import DonationAdministrator


log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Revoke a named account's donation administration access and passkeys."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, *args, **options):
        with transaction.atomic():
            try:
                admin = DonationAdministrator.objects.select_for_update().get(
                    user__username=options["username"],
                )
            except DonationAdministrator.DoesNotExist as exc:
                raise CommandError("No donation administrator has that username.") from exc
            admin.enabled = False
            admin.version += 1
            admin.enrollment_hash = ""
            admin.enrollment_expires_at = None
            admin.save(update_fields=["enabled", "version", "enrollment_hash", "enrollment_expires_at"])
            admin.passkeys.all().delete()
        log.info("Donation administration revoked for user_id=%s", admin.user_id)
        self.stdout.write("Donation administration access and passkeys revoked.")
