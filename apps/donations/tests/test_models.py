from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.donations.models import Campaign, Payment, PaymentAdjustment


class CampaignProgressTests(TestCase):
    def test_only_verified_net_and_adjustments_are_counted(self):
        campaign = Campaign.objects.create(year=2026, target_usd=Decimal("100.00"))
        paid = Payment.objects.create(
            campaign=campaign, paypal_id="paid", gross_usd=Decimal("10.00"),
            fee_usd=Decimal("0.50"), net_usd=Decimal("9.50"), status=Payment.COMPLETED,
        )
        Payment.objects.create(
            campaign=campaign, paypal_id="pending", gross_usd=Decimal("100.00"),
            net_usd=Decimal("99.00"), status=Payment.PENDING,
        )
        Payment.objects.create(
            campaign=campaign, paypal_id="unknown-net", gross_usd=Decimal("10.00"),
            status=Payment.COMPLETED,
        )
        PaymentAdjustment.objects.create(
            payment=paid, paypal_id="refund", amount_usd=Decimal("-2.00"), occurred_at=timezone.now(),
        )
        self.assertEqual(campaign.net_usd, Decimal("7.50"))
        PaymentAdjustment.objects.create(
            payment=paid, paypal_id="unknown-refund", occurred_at=timezone.now(),
        )
        self.assertEqual(campaign.net_usd, Decimal("0.00"))
