from django.core.management.base import BaseCommand

from apps.accounts.privacy import KEEP_IP_DAYS, prune_ip_addresses


class Command(BaseCommand):
    help = (
        "Clear the IP addresses saved with posts, private messages and comments once they are "
        f"older than {KEEP_IP_DAYS} days, so they aren't kept forever."
    )

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=KEEP_IP_DAYS,
                            help=f"Keep this many days of IP addresses (default {KEEP_IP_DAYS})")

    def handle(self, *args, **options):
        cleared = prune_ip_addresses(days=options["days"])
        self.stdout.write(f"Cleared {cleared} old IP address(es).")
