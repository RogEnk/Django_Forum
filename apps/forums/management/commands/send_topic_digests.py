from django.core.management.base import BaseCommand

from apps.forums import subscriptions
from apps.forums.models import TopicSubscription
from apps.pages import site_settings


class Command(BaseCommand):
    help = (
        "Email the daily and weekly digests of new replies in followed topics that are due. "
        "Run it every hour (scripts/send-digests.sh); it only sends what is due, so running "
        "it more often, or missing a run, is harmless."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "frequency", nargs="*", choices=[TopicSubscription.DAILY, TopicSubscription.WEEKLY],
            help="Only this kind of digest (default: both).",
        )

    def handle(self, *args, frequency=(), **options):
        site_settings.activate_time_zone()
        for kind in frequency or (TopicSubscription.DAILY, TopicSubscription.WEEKLY):
            subscriptions.send_digests(kind, report=self.stdout.write)
