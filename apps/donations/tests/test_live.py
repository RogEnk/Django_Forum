"""Live PayPal mode, and importing earlier donations from PayPal's history."""
import json
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.donations import history
from apps.donations.forms import DonationSettingsForm
from apps.donations.models import (
    Campaign, DonationOrder, DonationSettings, Payment, PaymentAdjustment, WebhookIssue,
)
from apps.donations.paypal import PayPalError, approval_link
from apps.donations.supporters import supporter_ids


def settings_data(**changes):
    data = {
        "mode": "live", "client_id": "live-client", "client_secret": "live-secret", "webhook_id": "LIVEHOOK",
        "monthly_plan_id": "", "monthly_presets": "5.00", "checkout_enabled": "",
    }
    data.update(changes)
    return {key: value for key, value in data.items() if value != ""}


class LiveModeTests(TestCase):
    def setUp(self):
        self.config = DonationSettings.objects.create(
            pk=1, mode="sandbox", client_id="sandbox-client", encrypted_secret=b"x", webhook_id="SANDBOXHOOK",
            checkout_enabled=True, monthly_plan_id="P-SANDBOX",
        )
        DonationOrder.objects.create(session_hash="h", amount_usd=Decimal("5.00"), client_id="sandbox-client")
        self.year = timezone.localdate().year
        self.campaign = Campaign.objects.create(year=self.year, target_usd=Decimal("100.00"))

    def form(self, **changes):
        return DonationSettingsForm(settings_data(**changes), instance=DonationSettings.objects.get(pk=1))

    def test_approval_links_must_match_the_environment(self):
        live = {"links": [{"rel": "approve", "href": "https://www.paypal.com/checkoutnow?token=1"}]}
        sandbox = {"links": [{"rel": "approve", "href": "https://www.sandbox.paypal.com/checkoutnow?token=1"}]}
        self.assertEqual(approval_link(live, "live"), "https://www.paypal.com/checkoutnow?token=1")
        with self.assertRaises(PayPalError):
            approval_link(sandbox, "live")
        with self.assertRaises(PayPalError):
            approval_link(live, "sandbox")

    def test_switch_to_live_keeps_sandbox_history_but_needs_new_details_and_checkout_off(self):
        self.assertFalse(self.form(client_id="sandbox-client").is_valid())
        self.assertFalse(self.form(client_secret="").is_valid())
        self.assertFalse(self.form(webhook_id="SANDBOXHOOK").is_valid())
        self.assertFalse(self.form(monthly_plan_id="P-SANDBOX").is_valid())
        self.assertFalse(self.form(checkout_enabled="on").is_valid())
        form = self.form()
        self.assertTrue(form.is_valid(), form.errors)

    def test_no_way_back_to_sandbox_after_live_donations(self):
        self.config.mode, self.config.client_id = "live", "live-client"
        self.config.save()
        DonationOrder.objects.create(session_hash="h", amount_usd=Decimal("5.00"), client_id="live-client",
                                     environment="live")
        self.assertFalse(self.form(mode="sandbox", client_id="other").is_valid())
        # Nor can the live account be swapped while it has donations.
        self.assertFalse(self.form(client_id="another-live", client_secret="").is_valid())

    def test_switching_to_live_closes_sandbox_webhook_issues(self):
        from apps.donations.models import DonationAdministrator

        user = get_user_model().objects.create_superuser("admin", "a@example.com", "pw")
        DonationAdministrator.objects.create(user=user)
        WebhookIssue.objects.create(event_id="WH-1", event_type="PAYMENT.CAPTURE.REFUNDED")
        DonationSettings.objects.filter(pk=1).update(financial_review_required=True)
        self.client.force_login(user)
        session = self.client.session
        session["donation_verified"] = {"user": user.pk, "version": 1, "at": __import__("time").time()}
        session.save()
        with patch("apps.donations.views.encrypt", return_value=b"enc"):
            response = self.client.post(reverse("donations:settings"), settings_data(), secure=True)
        self.assertEqual(response.status_code, 200)
        config = DonationSettings.objects.get(pk=1)
        self.assertEqual((config.mode, config.financial_review_required), ("live", False))
        self.assertFalse(WebhookIssue.objects.filter(resolved_at__isnull=True).exists())

    def test_live_progress_ignores_sandbox_money_and_is_public(self):
        Payment.objects.create(campaign=self.campaign, paypal_id="S1", gross_usd=Decimal("50.00"),
                               net_usd=Decimal("48.00"), status=Payment.COMPLETED)
        Payment.objects.create(campaign=self.campaign, paypal_id="L1", environment="live", gross_usd=Decimal("10.00"),
                               net_usd=Decimal("9.50"), status=Payment.COMPLETED)
        self.config.mode = "live"
        self.config.save()
        self.assertEqual(self.campaign.mode_net_usd, Decimal("9.50"))
        page = self.client.get(reverse("donations:index"))
        self.assertContains(page, "$9.50 of $100.00 USD")
        self.assertNotContains(page, "sandbox")
        sidebar = self.client.get(reverse("forums:index"))
        self.assertContains(sidebar, "$9.50 of $100.00 USD")
        self.assertContains(sidebar, 'href="%s">Donate</a>' % reverse("donations:index"))

    def test_supporter_badge_follows_the_current_environment(self):
        member = get_user_model().objects.create_user("member", show_supporter_badge=True)
        Payment.objects.create(user=member, paypal_id="S1", gross_usd=Decimal("5.00"), net_usd=Decimal("4.50"),
                               status=Payment.COMPLETED)
        self.assertEqual(supporter_ids([member.pk]), {member.pk})
        self.config.mode = "live"
        self.config.save()
        self.assertEqual(supporter_ids([member.pk]), set())

    def test_live_order_records_live_payment(self):
        from apps.donations import checkout

        self.config.mode, self.config.client_id = "live", "live-client"
        self.config.save()
        order = DonationOrder.objects.create(session_hash="h", amount_usd=Decimal("10.00"), client_id="live-client",
                                             environment="live", paypal_order_id="ORDER-1")
        paypal = MagicMock()
        paypal.capture_order.return_value = {
            "id": "ORDER-1", "status": "COMPLETED",
            "purchase_units": [{"reference_id": str(order.pk), "payments": {"captures": [{
                "id": "CAPTURE-1", "status": "COMPLETED", "create_time": timezone.now().isoformat(),
                "amount": {"currency_code": "USD", "value": "10.00"},
                "seller_receivable_breakdown": {
                    "paypal_fee": {"currency_code": "USD", "value": "0.50"},
                    "net_amount": {"currency_code": "USD", "value": "9.50"},
                },
            }]}}],
        }
        with patch("apps.donations.checkout.PayPal", return_value=paypal):
            payment = checkout.complete_order(order.pk, capture=True)
        self.assertEqual(payment.environment, "live")
        # A sandbox order can't be finished once the site is live.
        old = DonationOrder.objects.filter(environment="sandbox").first()
        with self.assertRaises(PayPalError):
            checkout.paypal_client(old)

    @patch("apps.donations.checkout.paypal_client")
    def test_payments_of_older_subscriptions_are_left_to_the_history_import(self, factory):
        event = {
            "id": "WH-2", "event_type": "PAYMENT.SALE.COMPLETED",
            "resource": {"id": "SALE-1", "billing_agreement_id": "I-OLDSUB", "create_time": timezone.now().isoformat()},
        }
        response = self.client.post(reverse("donations:webhook"), json.dumps(event), content_type="application/json")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(WebhookIssue.objects.exists())


def row(transaction_id, code, amount, fee="0.00", currency="USD", status="S", reference="", reference_type="",
        when="2026-02-21T17:04:05+0000"):
    return {
        "transaction_id": transaction_id, "transaction_event_code": code, "transaction_status": status,
        "transaction_initiation_date": when,
        "transaction_amount": {"currency_code": currency, "value": amount},
        "fee_amount": {"currency_code": currency, "value": fee},
        "paypal_reference_id": reference, "paypal_reference_id_type": reference_type,
    }


class PayPalHistoryTests(TestCase):
    def setUp(self):
        self.config = DonationSettings.objects.create(
            pk=1, mode="live", client_id="live-client", encrypted_secret=b"x", webhook_id="HOOK",
        )
        self.campaign = Campaign.objects.create(year=2026, target_usd=Decimal("1000.00"))
        self.rows = [
            row("ONE1", "T0013", "25.00", "-1.59"),
            row("SUB1", "T0002", "5.00", "-0.45", reference="I-ABC", reference_type="SUB"),
            row("GBP1", "T0007", "70.00", "-3.46", currency="GBP"),
            row("CONV1", "T0200", "-66.54", currency="GBP", reference="GBP1"),
            row("CONV2", "T0200", "84.10", reference="GBP1"),
            row("EUR1", "T0007", "20.00", "-1.00", currency="EUR"),
            row("PEND1", "T0002", "5.00", status="P"),
            row("REF1", "T1107", "-5.00", "0.15", reference="SUB1"),
            row("OUT1", "T0400", "-100.00"),
            row("OLDSUB1", "T0002", "6.00", "-0.50", reference="I-OLDBUTTON", reference_type="TXN"),
            row("BILL1", "T0003", "-20.00"),
        ]

    def test_classify(self):
        found = history.classify(self.rows)
        payments = {item.paypal_id: item for item in found.payments}
        self.assertEqual(set(payments), {"ONE1", "SUB1", "GBP1", "OLDSUB1"})
        self.assertEqual(payments["OLDSUB1"].subscription_id, "I-OLDBUTTON")
        self.assertEqual((payments["ONE1"].fee_usd, payments["ONE1"].net_usd), (Decimal("1.59"), Decimal("23.41")))
        self.assertEqual(payments["SUB1"].subscription_id, "I-ABC")
        gbp = payments["GBP1"]
        self.assertEqual(gbp.net_usd, Decimal("84.10"))
        self.assertEqual(gbp.gross_usd, Decimal("88.47"))  # 84.10 x 70.00 / 66.54
        self.assertEqual(gbp.fee_usd + gbp.net_usd, gbp.gross_usd)
        self.assertEqual([(a.payment_id, a.amount_usd) for a in found.adjustments], [("SUB1", Decimal("-4.85"))])
        self.assertIn("received in EUR and not converted to USD", found.skipped)
        self.assertIn("money out: T0400 withdrawal to bank", found.skipped)
        self.assertIn("money out: T0003 pre-approved/billing agreement payment", found.skipped)

    def test_apply_merges_with_ipb_and_checkout_payments_and_is_repeatable(self):
        member = get_user_model().objects.create_user("donor")
        Payment.objects.create(paypal_id="GBP1", environment="live", source=Payment.IPB, user=member,
                               gross_usd=Decimal("108.50"), status=Payment.COMPLETED, paid_at=timezone.now())
        Payment.objects.create(paypal_id="ONE1", environment="live", campaign=self.campaign, gross_usd=Decimal("25.00"),
                               fee_usd=Decimal("1.59"), net_usd=Decimal("23.41"), status=Payment.COMPLETED)
        found = history.classify(self.rows)
        counts = history.apply(found, "live")
        self.assertEqual((counts["added"], counts["updated"], counts["unchanged"], counts["adjustments"]), (2, 1, 1, 1))
        gbp = Payment.objects.get(paypal_id="GBP1")
        self.assertEqual((gbp.user, gbp.net_usd, gbp.source), (member, Decimal("84.10"), Payment.IPB))
        sub = Payment.objects.get(paypal_id="SUB1")
        self.assertEqual((sub.source, sub.campaign, sub.paypal_subscription_id), ("paypal_history", self.campaign, "I-ABC"))
        self.assertEqual(PaymentAdjustment.objects.get().amount_usd, Decimal("-4.85"))
        # 23.41 + 84.10 + 4.55 - 4.85 + 5.50
        self.assertEqual(self.campaign.live_net_usd, Decimal("112.71"))
        history.apply(history.classify(self.rows), "live")
        self.assertEqual((Payment.objects.count(), PaymentAdjustment.objects.count()), (4, 1))

    def test_command_reads_in_31_day_windows_and_only_saves_with_apply(self):
        paypal = MagicMock()
        paypal.search_transactions.side_effect = lambda start, end, page: {
            "transaction_details": [{"transaction_info": r} for r in self.rows] if start.startswith("2026-01-01") else [],
            "total_pages": 1,
        }
        out = StringIO()
        with patch("apps.donations.management.commands.donation_import_paypal.PayPal", return_value=paypal), \
                patch("django.utils.timezone.now", return_value=timezone.make_aware(timezone.datetime(2026, 3, 15))):
            call_command("donation_import_paypal", "--since", "2026-01-01", stdout=out)
            self.assertFalse(Payment.objects.exists())
            self.assertIn("2026: 4 payment(s), 2 from subscriptions", out.getvalue())
            call_command("donation_import_paypal", "--since", "2026-01-01", "--apply", stdout=out)
        self.assertEqual(Payment.objects.count(), 4)
        windows = [call.args for call in paypal.search_transactions.call_args_list]
        self.assertEqual(len(windows), 6)  # three 30-day windows, run twice
        for start, end, _ in windows:
            self.assertLessEqual(
                timezone.datetime.fromisoformat(end.replace("Z", "+00:00"))
                - timezone.datetime.fromisoformat(start.replace("Z", "+00:00")), timedelta(days=31),
            )

    def test_command_explains_missing_transaction_search_permission(self):
        from django.core.management.base import CommandError

        paypal = MagicMock()
        paypal.search_transactions.side_effect = PayPalError("PayPal returned HTTP 403.", log_reason="paypal_http_403")
        with patch("apps.donations.management.commands.donation_import_paypal.PayPal", return_value=paypal):
            with self.assertRaisesMessage(CommandError, "Transaction search"):
                call_command("donation_import_paypal", "--days", "7", stdout=StringIO())
