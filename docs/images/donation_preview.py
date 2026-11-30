# Sets up the sample forum's sandbox donation page for the screenshots, with
# made-up PayPal ids (no secret, nothing that can reach PayPal) and a few
# made-up sandbox payments so the target shows some progress.
#
#   python manage.py shell < docs/images/donation_preview.py
#
# Only for a throwaway demo_data forum. Never run it on a real site.
from decimal import Decimal

from django.utils import timezone

from apps.accounts.models import User
from apps.donations.models import Campaign, DonationSettings, Payment

if User.objects.filter(username="Kestrel", email="kestrel@example.com").count() != 1:
    raise SystemExit("This is only for the demo_data sample forum.")

DonationSettings.objects.update_or_create(pk=1, defaults=dict(
    mode=DonationSettings.SANDBOX, client_id="SAMPLE-SANDBOX-CLIENT-ID", webhook_id="SAMPLE-WEBHOOK-ID",
    checkout_enabled=True, monthly_plan_id="P-SAMPLEPLAN", monthly_presets="5.00, 10.00, 25.00",
))
now = timezone.now()
campaign, _ = Campaign.objects.update_or_create(year=now.year, defaults={"target_usd": Decimal("1200.00")})
Campaign.objects.update_or_create(year=now.year + 1, defaults={"target_usd": Decimal("1500.00")})
for i, (name, gross, fee) in enumerate([
    ("Bluebird", "50.00", "2.24"), ("Skylark", "25.00", "1.37"), (None, "100.00", "3.98"),
    ("Corsair", "10.00", "0.84"), ("Pathfinder", "250.00", "9.24"),
]):
    gross, fee = Decimal(gross), Decimal(fee)
    Payment.objects.update_or_create(paypal_id=f"SAMPLE-CAPTURE-{i + 1}", defaults=dict(
        campaign=campaign, user=User.objects.filter(username=name).first() if name else None,
        environment=DonationSettings.SANDBOX, gross_usd=gross, fee_usd=fee, net_usd=gross - fee,
        status=Payment.COMPLETED, paid_at=now,
    ))
print("Sandbox donation preview ready.")
