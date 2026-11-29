import json
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.donations.models import Campaign, DonationOrder, DonationSettings, Payment, PaymentAdjustment, WebhookIssue
from apps.donations.paypal import PayPalError, WebhookVerificationError


class SandboxCheckoutTests(TestCase):
    def setUp(self):
        self.config = DonationSettings.objects.create(
            pk=1, mode="sandbox", client_id="client", encrypted_secret=b"encrypted",
            webhook_id="hook", sandbox_checkout_enabled=True,
        )
        self.campaign = Campaign.objects.create(year=timezone.localdate().year, target_usd=Decimal("100.00"))
        self.index = reverse("donations:index")

    def prepare(self, client=None, **data):
        client = client or self.client
        response = client.post(self.index, {"amount_usd": "10.00", **data}, secure=True)
        self.assertEqual(response.status_code, 302)
        return DonationOrder.objects.get(pk=response.url.split("/")[-2])

    def start(self, order, paypal):
        paypal.create_order.return_value = {
            "id": "ORDER-1", "links": [{"rel": "payer-action", "href": "https://www.sandbox.paypal.com/checkoutnow"}],
        }
        with patch("apps.donations.checkout.sandbox_client", return_value=paypal):
            return self.client.post(reverse("donations:start", args=[order.pk]), secure=True)

    def capture(self, order):
        return {
            "id": "ORDER-1", "status": "COMPLETED",
            "purchase_units": [{"reference_id": str(order.pk), "payments": {"captures": [{
                "id": "CAPTURE-1", "status": "COMPLETED",
                "create_time": timezone.now().isoformat(),
                "amount": {"currency_code": "USD", "value": "10.00"},
                "seller_receivable_breakdown": {
                    "paypal_fee": {"currency_code": "USD", "value": "0.50"},
                    "net_amount": {"currency_code": "USD", "value": "9.50"},
                },
            }]}}],
        }

    @patch("apps.donations.checkout.sandbox_client")
    def test_guest_checkout_uses_server_values_and_captures_once(self, factory):
        order = self.prepare(user="999", amount_usd="10.00")
        self.assertIsNone(order.user)
        paypal = factory.return_value
        response = self.start(order, paypal)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "https://www.sandbox.paypal.com/checkoutnow")
        paypal.capture_order.return_value = self.capture(order)
        return_url = reverse("donations:return", args=[order.pk])
        self.assertEqual(self.client.get(return_url, secure=True).status_code, 200)
        paypal.capture_order.assert_not_called()
        complete_url = reverse("donations:complete", args=[order.pk])
        self.assertEqual(self.client.post(complete_url, secure=True).status_code, 302)
        self.assertEqual(self.client.post(complete_url, secure=True).status_code, 302)
        paypal.capture_order.assert_called_once()
        payment = Payment.objects.get()
        self.assertEqual(payment.campaign, self.campaign)
        self.assertEqual(payment.net_usd, Decimal("9.50"))
        self.assertEqual(self.campaign.net_usd, Decimal("9.50"))

    def test_member_linkage_anonymity_and_session_ownership(self):
        user = get_user_model().objects.create_user("donor", password="password")
        self.client.force_login(user)
        linked = self.prepare(user="999")
        anonymous = self.prepare(anonymous="on")
        self.assertEqual(linked.user, user)
        self.assertIsNone(anonymous.user)
        self.assertEqual(Client().get(reverse("donations:review", args=[linked.pk]), secure=True).status_code, 403)

    def test_disabled_checkout_and_untrusted_approval_link_are_rejected(self):
        self.config.sandbox_checkout_enabled = False
        self.config.save(update_fields=["sandbox_checkout_enabled"])
        self.assertEqual(self.client.post(self.index, {"amount_usd": "10"}, secure=True).status_code, 403)
        self.config.sandbox_checkout_enabled = True
        self.config.save(update_fields=["sandbox_checkout_enabled"])
        order = self.prepare()
        with patch("apps.donations.checkout.sandbox_client") as factory:
            factory.return_value.create_order.return_value = {
                "id": "ORDER-1", "links": [{"rel": "approve", "href": "https://paypal.com.evil.invalid/"}],
            }
            response = self.client.post(reverse("donations:start", args=[order.pk]), secure=True)
        self.assertEqual(response.status_code, 503)
        order.refresh_from_db()
        self.assertIsNone(order.paypal_order_id)

    def test_unavailable_monthly_or_fee_coverage_is_not_silently_downgraded(self):
        for field in ("monthly", "cover_fees"):
            response = self.client.post(self.index, {"amount_usd": "10", field: "on"}, secure=True)
            self.assertContains(response, "not available")
        self.assertFalse(DonationOrder.objects.exists())

    @patch("apps.donations.checkout.sandbox_client")
    def test_signed_webhooks_are_idempotent_and_refunds_never_inflate_progress(self, factory):
        order = self.prepare()
        paypal = factory.return_value
        self.start(order, paypal)
        paypal.get_order.return_value = self.capture(order)
        webhook = reverse("donations:webhook")
        event = {"id": "EVENT-1", "event_type": "PAYMENT.CAPTURE.COMPLETED", "resource": {
            "id": "CAPTURE-1", "supplementary_data": {"related_ids": {"order_id": "ORDER-1"}},
        }}
        payload = json.dumps(event)
        self.assertEqual(self.client.post(webhook, payload, content_type="application/json").status_code, 204)
        self.assertEqual(self.client.post(webhook, payload, content_type="application/json").status_code, 204)
        self.assertEqual(Payment.objects.count(), 1)
        refund = {"id": "EVENT-2", "event_type": "PAYMENT.CAPTURE.REFUNDED", "resource": {
            "id": "REFUND-1", "supplementary_data": {"related_ids": {"capture_id": "CAPTURE-1"}},
        }}
        paypal.get_refund.return_value = {"id": "REFUND-1", "status": "COMPLETED"}
        for _ in range(2):
            self.assertEqual(self.client.post(webhook, json.dumps(refund), content_type="application/json").status_code, 204)
        self.assertEqual(PaymentAdjustment.objects.count(), 1)
        self.assertIsNone(PaymentAdjustment.objects.get().amount_usd)
        self.assertEqual(self.campaign.net_usd, Decimal("0.00"))
        paypal.get_refund.return_value.update({
            "amount": {"currency_code": "USD", "value": "2.00"},
            "links": [{"rel": "up", "href": "https://api-m.sandbox.paypal.com/v2/payments/captures/CAPTURE-1"}],
            "seller_payable_breakdown": {
                "gross_amount": {"currency_code": "USD", "value": "2.00"},
                "net_amount": {"currency_code": "USD", "value": "2.00"},
            },
        })
        self.assertEqual(self.client.post(webhook, json.dumps(refund), content_type="application/json").status_code, 204)
        self.assertEqual(self.client.post(webhook, json.dumps(refund), content_type="application/json").status_code, 204)
        self.assertEqual(PaymentAdjustment.objects.count(), 1)
        self.assertEqual(self.campaign.net_usd, Decimal("7.50"))
        paypal.get_refund.return_value["seller_payable_breakdown"]["net_amount"]["value"] = "1.50"
        self.assertEqual(self.client.post(webhook, json.dumps(refund), content_type="application/json").status_code, 503)
        self.assertIsNone(self.campaign.net_usd)
        paypal.get_refund.return_value["seller_payable_breakdown"]["net_amount"]["value"] = "2.00"
        self.assertEqual(self.client.post(webhook, json.dumps(refund), content_type="application/json").status_code, 204)
        self.assertEqual(self.campaign.net_usd, Decimal("7.50"))
        paypal.verify_webhook.side_effect = WebhookVerificationError("invalid signature")
        self.assertEqual(self.client.post(webhook, payload, content_type="application/json").status_code, 400)
        paypal.verify_webhook.side_effect = PayPalError("unavailable")
        self.assertEqual(self.client.post(webhook, payload, content_type="application/json").status_code, 503)

    @patch("apps.donations.checkout.sandbox_client")
    def test_out_of_order_financial_event_withholds_progress_until_retry(self, factory):
        order = self.prepare()
        paypal = factory.return_value
        event = {"id": "EVENT-1", "event_type": "PAYMENT.CAPTURE.COMPLETED", "resource": {
            "id": "CAPTURE-1", "supplementary_data": {"related_ids": {"order_id": "ORDER-1"}},
        }}
        payload = json.dumps(event)
        url = reverse("donations:webhook")
        self.assertEqual(self.client.post(url, payload, content_type="application/json").status_code, 503)
        self.assertIsNone(self.campaign.net_usd)
        self.start(order, paypal)
        paypal.get_order.return_value = self.capture(order)
        self.assertEqual(self.client.post(url, payload, content_type="application/json").status_code, 204)
        self.assertEqual(self.campaign.net_usd, Decimal("9.50"))

    @patch("apps.donations.checkout.sandbox_client")
    def test_refund_without_event_capture_id_uses_verified_refund_link(self, factory):
        order = self.prepare()
        paypal = factory.return_value
        self.start(order, paypal)
        paypal.get_order.return_value = self.capture(order)
        checkout = {"id": "EVENT-1", "event_type": "PAYMENT.CAPTURE.COMPLETED", "resource": {
            "id": "CAPTURE-1", "supplementary_data": {"related_ids": {"order_id": "ORDER-1"}},
        }}
        url = reverse("donations:webhook")
        self.assertEqual(self.client.post(url, json.dumps(checkout), content_type="application/json").status_code, 204)
        refund = {"id": "EVENT-2", "event_type": "PAYMENT.CAPTURE.REFUNDED", "resource": {"id": "REFUND-1"}}
        paypal.get_refund.return_value = {
            "id": "REFUND-1", "status": "COMPLETED",
            "amount": {"currency_code": "USD", "value": "2.00"},
            "seller_payable_breakdown": {
                "gross_amount": {"currency_code": "USD", "value": "2.00"},
                "net_amount": {"currency_code": "USD", "value": "2.00"},
            },
            "links": [{"rel": "up", "href": "https://api.sandbox.paypal.com/v2/payments/captures/CAPTURE-1"}],
        }
        for _ in range(2):
            self.assertEqual(self.client.post(url, json.dumps(refund), content_type="application/json").status_code, 204)
        self.assertEqual(PaymentAdjustment.objects.count(), 1)
        self.assertEqual(self.campaign.net_usd, Decimal("7.50"))

    @patch("apps.donations.checkout.sandbox_client")
    def test_refund_without_trusted_capture_link_withholds_progress(self, factory):
        paypal = factory.return_value
        paypal.get_refund.return_value = {
            "id": "REFUND-1", "status": "COMPLETED",
            "links": [{"rel": "up", "href": "https://api.sandbox.paypal.com.evil.invalid/v2/payments/captures/CAPTURE-1"}],
        }
        refund = {"id": "EVENT-2", "event_type": "PAYMENT.CAPTURE.REFUNDED", "resource": {"id": "REFUND-1"}}
        self.assertEqual(self.client.post(reverse("donations:webhook"), json.dumps(refund),
                                          content_type="application/json").status_code, 503)
        self.assertIsNone(self.campaign.net_usd)
        self.assertFalse(PaymentAdjustment.objects.exists())

    @patch("apps.donations.checkout.sandbox_client")
    def test_refund_event_capture_must_match_refund_detail(self, factory):
        paypal = factory.return_value
        paypal.get_refund.return_value = {
            "id": "REFUND-1", "status": "COMPLETED",
            "links": [{"rel": "up", "href": "https://api.sandbox.paypal.com/v2/payments/captures/OTHER"}],
        }
        refund = {"id": "EVENT-2", "event_type": "PAYMENT.CAPTURE.REFUNDED", "resource": {
            "id": "REFUND-1", "supplementary_data": {"related_ids": {"capture_id": "CAPTURE-1"}},
        }}
        self.assertEqual(self.client.post(reverse("donations:webhook"), json.dumps(refund),
                                          content_type="application/json").status_code, 503)
        self.assertIsNone(self.campaign.net_usd)
        self.assertFalse(PaymentAdjustment.objects.exists())

    @patch("apps.donations.paypal.decrypt", return_value="secret")
    def test_webhook_logs_safe_reason_for_missing_verification_headers(self, decrypt):
        event = {
            "id": "EVENT-1", "event_type": "PAYMENT.CAPTURE.COMPLETED",
            "resource": {"payer": "sensitive-test-data"},
        }
        with self.assertLogs("apps.donations.checkout_views", level="WARNING") as logs:
            response = self.client.post(
                reverse("donations:webhook"), json.dumps(event), content_type="application/json",
            )
        self.assertEqual(response.status_code, 503)
        self.assertIn("phase=verification reason=missing_verification_data", logs.output[0])
        self.assertNotIn("sensitive-test-data", logs.output[0])

    def test_webhook_status_reports_only_unresolved_reviews(self):
        self.config.financial_review_required = True
        self.config.save(update_fields=["financial_review_required"])
        WebhookIssue.objects.create(event_id="EVENT-OPEN", event_type="PAYMENT.CAPTURE.REFUNDED")
        WebhookIssue.objects.create(
            event_id="EVENT-RESOLVED", event_type="PAYMENT.CAPTURE.COMPLETED", resolved_at=timezone.now(),
        )
        output = StringIO()
        call_command("donation_webhook_status", stdout=output)
        report = output.getvalue()
        self.assertIn("Financial review required: yes", report)
        self.assertIn("Unresolved financial webhook events: 1", report)
        self.assertIn("PAYMENT.CAPTURE.REFUNDED (EVENT-OPEN)", report)
        self.assertNotIn("EVENT-RESOLVED", report)
