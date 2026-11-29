from django.core.management.base import BaseCommand

from apps.donations.models import DonationSettings, WebhookIssue


class Command(BaseCommand):
    help = "Report unresolved donation webhook financial reviews."

    def handle(self, *args, **options):
        config = DonationSettings.objects.filter(pk=1).first()
        issues = WebhookIssue.objects.filter(resolved_at__isnull=True).order_by("first_seen_at")
        count = issues.count()
        if config is None:
            self.stdout.write("Donation settings: not configured.")
        else:
            self.stdout.write(f"Financial review required: {'yes' if config.financial_review_required else 'no'}")
        self.stdout.write(f"Unresolved financial webhook events: {count}")
        for issue in issues[:50]:
            self.stdout.write(f"  {issue.first_seen_at.isoformat()} {issue.event_type} ({issue.event_id})")
        if count > 50:
            self.stdout.write(f"  {count - 50} additional unresolved events not shown.")
