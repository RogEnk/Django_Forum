from django.core.management.base import BaseCommand

from apps.notifications.services import KEEP_READ, KEEP_UNREAD, prune


class Command(BaseCommand):
    help = f"Delete read notifications older than {KEEP_READ.days} days and unread ones older than {KEEP_UNREAD.days}."

    def handle(self, *args, **options):
        self.stdout.write(f"Deleted {prune()} old notification(s)")
