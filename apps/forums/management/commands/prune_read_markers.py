from django.core.management.base import BaseCommand

from apps.forums import unread


class Command(BaseCommand):
    help = "Delete topic and forum read markers older than the unread window; they no longer change anything."

    def handle(self, *args, **options):
        removed = unread.prune()
        self.stdout.write(f"Removed {removed} old read markers.")
