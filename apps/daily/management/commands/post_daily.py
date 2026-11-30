from django.core.management.base import BaseCommand

from apps.daily import services


class Command(BaseCommand):
    help = "Post the quote and joke of the day where the admin's daily posts say, once their hour has come."

    def handle(self, *args, **options):
        for post in services.post_due():
            self.stdout.write(f"Posted {post.topic.title} (post {post.pk})")
