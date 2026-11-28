from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.accounts.models import User


class Command(BaseCommand):
    help = (
        "Delete sign-ups that never confirmed their email, so bots don't keep names taken. "
        "Only accounts that never signed in and weren't imported are touched."
    )

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=7, help="Older than this many days (default 7)")
        parser.add_argument("--apply", action="store_true", help="Delete them (default: only list them)")

    def handle(self, *args, **options):
        cutoff = timezone.now() - timedelta(days=options["days"])
        stale = User.objects.filter(
            is_active=False, last_login__isnull=True, ipb_id__isnull=True, is_staff=False,
            date_joined__lt=cutoff,
        )
        for user in stale:
            self.stdout.write(f"  {user.username} <{user.email}> joined {user.date_joined:%Y-%m-%d}")
        if options["apply"]:
            count = stale.count()
            stale.delete()
            self.stdout.write(f"Deleted {count} unconfirmed accounts.")
        else:
            self.stdout.write(f"{stale.count()} unconfirmed accounts. Add --apply to delete them.")
