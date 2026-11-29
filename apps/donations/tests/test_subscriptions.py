import json
import time
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.donations import subscriptions
from apps.donations.models import Campaign, DonationAdministrator, DonationOrder, DonationSettings, Payment
from apps.donations.paypal import PayPalError


class SandboxSubscriptionTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("donor", password="password")
        self.client.force_login(self.user)
        DonationSettings.objects.create(
            pk=1, mode="sandbox", client_id="client", encrypted_secret=b"encrypted",
            webhook_id="hook", sandbox_checkout_enabled=True, monthly_plan_id="P-TEST",
        )
        self.campaign = Campaign.objects.create(year=timezone.localdate().year, target_usd=Decimal("100.00"))

    def start_subscription(self, paypal):
        response = self.client.post(reverse("donations:index"), {
            "amount_usd": "12.34", "monthly": "on",
        }, secure=True)
        self.assertEqual(response.status_code, 302)
        order = DonationOrder.objects.get()
        paypal.create_subscription.return_value = {
            "id": "I-TEST", "links": [{"rel": "approve", "href": "https://www.sandbox.paypal.com/checkoutnow"}],
        }
        with patch("apps.donations.checkout.sandbox_client", return_value=paypal):
            self.assertEqual(self.client.post(reverse("donations:start", args=[order.pk]), secure=True).status_code, 302)
        order.refresh_from_db()
        return order

    def subscription_response(self, order):
        return {
            "id": "I-TEST", "plan_id": "P-TEST", "custom_id": str(order.pk),
            "plan_overridden": True, "status": "ACTIVE",
            "plan": {"billing_cycles": [{
                "sequence": 1, "pricing_scheme": {"fixed_price": {"currency_code": "USD", "value": "12.34"}},
            }]},
        }

    def transaction(self):
        return {
            "id": "SALE-1", "status": "COMPLETED", "time": timezone.now().isoformat(),
            "amount_with_breakdown": {
                "gross_amount": {"currency_code": "USD", "value": "12.34"},
                "fee_amount": {"currency_code": "USD", "value": "0.34"},
                "net_amount": {"currency_code": "USD", "value": "12.00"},
            },
        }

    @patch("apps.donations.checkout.sandbox_client")
    def test_monthly_status_is_not_revenue_and_transaction_is_idempotent(self, factory):
        paypal = factory.return_value
        order = self.start_subscription(paypal)
        self.assertEqual(order.subscription.user, self.user)
        paypal.get_subscription.return_value = self.subscription_response(order)
        with patch("apps.donations.checkout.sandbox_client", return_value=paypal):
            self.assertEqual(self.client.post(reverse("donations:complete", args=[order.pk]), secure=True).status_code, 302)
        order.subscription.refresh_from_db()
        self.assertEqual(order.subscription.status, "active")
        self.assertFalse(Payment.objects.exists())
        transaction = self.transaction()
        paypal.subscription_transactions.return_value = {"transactions": [transaction], "total_pages": 1}
        now = timezone.now()
        with patch("apps.donations.checkout.sandbox_client", return_value=paypal):
            subscriptions.reconcile(order.subscription.pk, now - timedelta(days=1), now + timedelta(days=1))
            subscriptions.reconcile(order.subscription.pk, now - timedelta(days=1), now + timedelta(days=1))
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(self.campaign.net_usd, Decimal("12.00"))
        self.assertEqual(Payment.objects.get().user, self.user)

    @patch("apps.donations.checkout.sandbox_client")
    def test_mismatch_and_incomplete_history_fail_without_counting(self, factory):
        paypal = factory.return_value
        order = self.start_subscription(paypal)
        response = self.subscription_response(order)
        response["plan"]["billing_cycles"][0]["pricing_scheme"]["fixed_price"]["value"] = "99.00"
        paypal.get_subscription.return_value = response
        with patch("apps.donations.checkout.sandbox_client", return_value=paypal):
            with self.assertRaises(PayPalError):
                subscriptions.refresh(order.pk)
            paypal.subscription_transactions.return_value = {"transactions": [self.transaction()], "total_pages": 2}
            with self.assertRaises(PayPalError):
                subscriptions.reconcile(order.subscription.pk, timezone.now() - timedelta(days=1), timezone.now())
        self.assertFalse(Payment.objects.exists())

    @patch("apps.donations.checkout.sandbox_client")
    def test_sale_webhook_requires_verified_history_and_handles_partial_refund(self, factory):
        paypal = factory.return_value
        order = self.start_subscription(paypal)
        transaction = self.transaction()
        paypal.subscription_transactions.return_value = {"transactions": [transaction], "total_pages": 1}
        event = {"id": "EVENT-1", "event_type": "PAYMENT.SALE.COMPLETED", "resource": {
            "id": "SALE-1", "billing_agreement_id": "I-TEST", "create_time": transaction["time"],
        }}
        payload = json.dumps(event)
        for _ in range(2):
            self.assertEqual(self.client.post(reverse("donations:webhook"), payload,
                                              content_type="application/json").status_code, 204)
        self.assertEqual(Payment.objects.count(), 1)
        refund = {"id": "EVENT-2", "event_type": "PAYMENT.SALE.REFUNDED", "resource": {
            "id": "REFUND-1", "sale_id": "SALE-1",
        }}
        self.assertEqual(self.client.post(reverse("donations:webhook"), json.dumps(refund),
                                          content_type="application/json").status_code, 204)
        self.assertEqual(self.campaign.net_usd, Decimal("0.00"))
        transaction["status"] = "PARTIALLY_REFUNDED"
        now = timezone.now()
        with patch("apps.donations.checkout.sandbox_client", return_value=paypal):
            subscriptions.reconcile(order.subscription.pk, now - timedelta(days=1), now + timedelta(days=1))
        self.assertEqual(self.campaign.net_usd, Decimal("0.00"))

    def test_history_administration_requires_step_up(self):
        url = reverse("donations:subscription_history")
        self.assertEqual(self.client.get(url, secure=True).status_code, 403)
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        admin = DonationAdministrator.objects.create(user=self.user)
        session = self.client.session
        session["donation_verified"] = {"user": self.user.pk, "version": admin.version, "at": time.time()}
        session.save()
        self.assertEqual(self.client.get(url, secure=True).status_code, 200)
