import json
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request

from django.test import SimpleTestCase

from apps.donations.models import DonationSettings
from apps.donations.paypal import PayPalError, PayPal, _response, verified_capture, verified_refund


def completed_order():
    return {
        "id": "ORDER-1", "status": "COMPLETED",
        "purchase_units": [{"payments": {"captures": [{
            "id": "CAPTURE-1", "status": "COMPLETED",
            "amount": {"currency_code": "USD", "value": "10.00"},
            "seller_receivable_breakdown": {
                "paypal_fee": {"currency_code": "USD", "value": "0.50"},
                "net_amount": {"currency_code": "USD", "value": "9.50"},
            },
        }]}}],
    }


def monthly_plan():
    return {
        "id": "P-TEST", "status": "ACTIVE", "payment_preferences": {},
        "billing_cycles": [{
            "sequence": 1, "tenure_type": "REGULAR", "total_cycles": 0,
            "frequency": {"interval_unit": "MONTH", "interval_count": 1},
            "pricing_scheme": {"fixed_price": {"currency_code": "USD", "value": "5.00"}},
        }],
    }


class PayPalClientTests(SimpleTestCase):
    def paypal_client(self, mode=DonationSettings.SANDBOX):
        config = DonationSettings(mode=mode, client_id="client", encrypted_secret=b"encrypted", webhook_id="hook")
        with patch("apps.donations.paypal.decrypt", return_value="secret"):
            return PayPal(config)

    def test_each_environment_uses_its_own_api(self):
        self.assertEqual(self.paypal_client().base_url, "https://api-m.sandbox.paypal.com")
        self.assertEqual(self.paypal_client(mode=DonationSettings.LIVE).base_url, "https://api-m.paypal.com")
        with self.assertRaises(PayPalError):
            self.paypal_client(mode="other")

    def test_transport_rejects_redirects_without_disclosing_response_body(self):
        error = HTTPError("https://api-m.sandbox.paypal.com/test", 302, "redirect", {}, BytesIO(b"secret"))
        with patch("apps.donations.paypal.build_opener") as opener:
            opener.return_value.open.side_effect = error
            with self.assertRaises(PayPalError) as caught:
                _response(Request("https://api-m.sandbox.paypal.com/test"))
        self.assertIn("302", str(caught.exception))
        self.assertNotIn("secret", str(caught.exception))
        self.assertEqual(caught.exception.log_reason, "paypal_http_302")
        self.assertIsNone(opener.call_args.args[0].redirect_request(None, None, 302, "", {}, "https://other.invalid"))

    def test_webhook_http_error_only_reports_allowlisted_codes_and_fields(self):
        url = "https://api-m.sandbox.paypal.com/v1/notifications/verify-webhook-signature"
        body = json.dumps({
            "name": "INVALID_REQUEST", "message": "secret message",
            "details": [
                {"issue": "INVALID_STRING_LENGTH", "field": "/webhook_event/resource/secret", "value": "secret"},
                {"issue": "secret", "field": "/secret"},
            ],
        }).encode()
        error = HTTPError(url, 400, "bad request", {}, BytesIO(body))
        with patch("apps.donations.paypal.build_opener") as opener:
            opener.return_value.open.side_effect = error
            with self.assertRaises(PayPalError) as caught:
                _response(Request(url))
        self.assertEqual(
            caught.exception.log_reason,
            "paypal_http_400_invalid_request_invalid_string_length_field_webhook_event",
        )
        self.assertNotIn("secret", str(caught.exception))
        self.assertNotIn("secret", caught.exception.log_reason)

    def test_webhook_http_error_with_unrecognized_or_invalid_body_is_safe(self):
        url = "https://api-m.sandbox.paypal.com/v1/notifications/verify-webhook-signature"
        for body in (b"secret", b'{"name":"secret","details":[{"field":"/secret","issue":"secret"}]}'):
            error = HTTPError(url, 400, "bad request", {}, BytesIO(body))
            with patch("apps.donations.paypal.build_opener") as opener:
                opener.return_value.open.side_effect = error
                with self.assertRaises(PayPalError) as caught:
                    _response(Request(url))
            self.assertEqual(caught.exception.log_reason, "paypal_http_400_detail_unavailable")

    def test_sandbox_order_uses_server_amount_and_idempotency_key(self):
        client = self.paypal_client()
        with patch("apps.donations.paypal._response", side_effect=[
            {"access_token": "test-token"}, {"id": "ORDER-1"},
        ]) as responses:
            result = client.create_order(Decimal("10.00"), "ref-1", "request-1",
                                         "https://forum.invalid/return", "https://forum.invalid/cancel")
        self.assertEqual(result["id"], "ORDER-1")
        token_request, order_request = [call.args[0] for call in responses.call_args_list]
        self.assertEqual(token_request.full_url, "https://api-m.sandbox.paypal.com/v1/oauth2/token")
        self.assertEqual(order_request.full_url, "https://api-m.sandbox.paypal.com/v2/checkout/orders")
        self.assertEqual(order_request.get_header("Paypal-request-id"), "request-1")
        self.assertEqual(order_request.get_header("Prefer"), "return=representation")
        payload = json.loads(order_request.data)
        self.assertEqual(payload["purchase_units"][0]["amount"], {"currency_code": "USD", "value": "10.00"})
        self.assertEqual(payload["purchase_units"][0]["reference_id"], "ref-1")

    def test_invalid_identifier_and_amount_are_rejected(self):
        client = self.paypal_client()
        with self.assertRaises(PayPalError):
            client.create_order(Decimal("NaN"), "ref", "request", "https://forum.invalid", "https://forum.invalid")
        with self.assertRaises(PayPalError):
            client.capture_order("../other", "request")
        with self.assertRaises(PayPalError):
            client.capture_order("ORDER-1", None)
        with self.assertRaises(PayPalError):
            client.create_order(Decimal("10000000000"), "ref", "request", "return", "cancel")

    def test_webhook_requires_paypal_success_and_all_signature_headers(self):
        client = self.paypal_client()
        headers = {
            "PAYPAL-AUTH-ALGO": "algorithm", "PAYPAL-CERT-URL": "certificate",
            "PAYPAL-TRANSMISSION-ID": "transmission", "PAYPAL-TRANSMISSION-SIG": "signature",
            "PAYPAL-TRANSMISSION-TIME": "timestamp",
        }
        client._access_token = "test-token"
        with patch.object(client, "_post", return_value={"verification_status": "SUCCESS"}) as post:
            client.verify_webhook(headers, {"id": "event"})
        self.assertEqual(post.call_args.args[1]["webhook_id"], "hook")
        self.assertEqual(post.call_args.args[1]["webhook_event"], {"id": "event"})
        with patch.object(client, "_post", return_value={"verification_status": "FAILURE"}):
            with self.assertRaises(PayPalError):
                client.verify_webhook(headers, {"id": "event"})
        del headers["PAYPAL-TRANSMISSION-SIG"]
        with self.assertRaises(PayPalError):
            client.verify_webhook(headers, {"id": "event"})

    def test_webhook_logs_distinguish_oauth_from_verification_api(self):
        client = self.paypal_client()
        headers = {
            "PAYPAL-AUTH-ALGO": "algorithm", "PAYPAL-CERT-URL": "certificate",
            "PAYPAL-TRANSMISSION-ID": "transmission", "PAYPAL-TRANSMISSION-SIG": "signature",
            "PAYPAL-TRANSMISSION-TIME": "timestamp",
        }
        error = PayPalError("PayPal returned HTTP 400.", log_reason="paypal_http_400")
        with patch.object(client, "_token", side_effect=error):
            with self.assertRaises(PayPalError) as caught:
                client.verify_webhook(headers, {"id": "event"})
        self.assertEqual(caught.exception.log_reason, "oauth_paypal_http_400")
        with patch.object(client, "_token", return_value="token"), patch.object(client, "_post", side_effect=error):
            with self.assertRaises(PayPalError) as caught:
                client.verify_webhook(headers, {"id": "event"})
        self.assertEqual(caught.exception.log_reason, "webhook_api_paypal_http_400")

    def test_subscription_overrides_monthly_price_after_checking_plan(self):
        client = self.paypal_client()
        with patch.object(client, "_get", return_value=monthly_plan()), \
             patch.object(client, "_post", return_value={"id": "I-TEST"}) as post:
            client.create_subscription("P-TEST", Decimal("12.34"), "reference", "request",
                                       "https://forum.invalid/return", "https://forum.invalid/cancel")
        payload = post.call_args.args[1]
        self.assertEqual(payload["plan"]["billing_cycles"][0]["pricing_scheme"]["fixed_price"],
                         {"currency_code": "USD", "value": "12.34"})
        self.assertEqual(payload["custom_id"], "reference")

    def test_subscription_details_request_includes_overridden_plan(self):
        client = self.paypal_client()
        with patch.object(client, "_get", return_value={"id": "I-TEST"}) as get:
            client.get_subscription("I-TEST")
        get.assert_called_once_with("/v1/billing/subscriptions/I-TEST", {"fields": "plan"})

    def test_subscription_rejects_plan_with_extra_charges_or_nonmonthly_cycle(self):
        client = self.paypal_client()
        plan = monthly_plan()
        plan["payment_preferences"]["setup_fee"] = {"currency_code": "USD", "value": "1.00"}
        with patch.object(client, "_get", return_value=plan), patch.object(client, "_post") as post:
            with self.assertRaises(PayPalError):
                client.create_subscription("P-TEST", Decimal("5.00"), "ref", "req", "return", "cancel")
            post.assert_not_called()
        plan = monthly_plan()
        plan["billing_cycles"][0]["frequency"]["interval_unit"] = "YEAR"
        with patch.object(client, "_get", return_value=plan), patch.object(client, "_post") as post:
            with self.assertRaises(PayPalError):
                client.create_subscription("P-TEST", Decimal("5.00"), "ref", "req", "return", "cancel")
            post.assert_not_called()


class PayPalCaptureTests(SimpleTestCase):
    def test_verified_net_is_used_only_when_reported(self):
        order = completed_order()
        result = verified_capture(order, "ORDER-1", Decimal("10.00"))
        self.assertEqual(result["net_usd"], Decimal("9.50"))
        del order["purchase_units"][0]["payments"]["captures"][0]["seller_receivable_breakdown"]
        self.assertIsNone(verified_capture(order, "ORDER-1", Decimal("10.00"))["net_usd"])

    def test_mismatched_order_capture_and_net_are_rejected(self):
        order = completed_order()
        for expected_id, amount in (("WRONG", Decimal("10.00")), ("ORDER-1", Decimal("11.00"))):
            with self.assertRaises(PayPalError):
                verified_capture(order, expected_id, amount)
        capture = order["purchase_units"][0]["payments"]["captures"][0]
        capture["seller_receivable_breakdown"]["net_amount"]["value"] = "9.99"
        with self.assertRaises(PayPalError):
            verified_capture(order, "ORDER-1", Decimal("10.00"))
        capture["seller_receivable_breakdown"]["net_amount"]["value"] = "9.50"
        capture["status"] = "PENDING"
        with self.assertRaises(PayPalError):
            verified_capture(order, "ORDER-1", Decimal("10.00"))

    def test_converted_capture_does_not_count_transaction_currency_as_receivable(self):
        order = completed_order()
        breakdown = order["purchase_units"][0]["payments"]["captures"][0]["seller_receivable_breakdown"]
        breakdown["receivable_amount"] = {"currency_code": "EUR", "value": "8.00"}
        self.assertIsNone(verified_capture(order, "ORDER-1", Decimal("10.00"))["net_usd"])
        breakdown["receivable_amount"] = {"currency_code": "USD", "value": "9.25"}
        self.assertEqual(verified_capture(order, "ORDER-1", Decimal("10.00"))["net_usd"], Decimal("9.25"))


class PayPalRefundTests(SimpleTestCase):
    def refund(self):
        return {
            "id": "REFUND-1", "status": "COMPLETED",
            "amount": {"currency_code": "USD", "value": "10.00"},
            "seller_payable_breakdown": {
                "gross_amount": {"currency_code": "USD", "value": "10.00"},
                "net_amount": {"currency_code": "USD", "value": "9.50"},
            },
            "links": [{"rel": "up", "href": "https://api-m.sandbox.paypal.com/v2/payments/captures/CAPTURE-1"}],
        }

    def test_full_refund_uses_verified_account_debit(self):
        self.assertEqual(
            verified_refund(self.refund(), "REFUND-1", "CAPTURE-1", Decimal("10.00")),
            Decimal("-9.50"),
        )

    def test_refund_accepts_observed_sandbox_api_host_but_not_lookalikes(self):
        refund = self.refund()
        refund["links"][0]["href"] = "https://api.sandbox.paypal.com/v2/payments/captures/CAPTURE-1"
        self.assertEqual(verified_refund(refund, "REFUND-1", "CAPTURE-1", Decimal("10.00")), Decimal("-9.50"))
        refund["links"][0]["href"] = "https://api.sandbox.paypal.com.evil.invalid/v2/payments/captures/CAPTURE-1"
        with self.assertRaises(PayPalError):
            verified_refund(refund, "REFUND-1", "CAPTURE-1", Decimal("10.00"))

    def test_refund_without_verified_link_or_usd_account_debit_is_unknown(self):
        refund = self.refund()
        refund["links"] = []
        self.assertIsNone(verified_refund(refund, "REFUND-1", "CAPTURE-1", Decimal("10.00")))
        refund = self.refund()
        refund["seller_payable_breakdown"]["net_amount_in_receivable_currency"] = {
            "currency_code": "EUR", "value": "8.00",
        }
        self.assertIsNone(verified_refund(refund, "REFUND-1", "CAPTURE-1", Decimal("10.00")))
        del refund["seller_payable_breakdown"]["net_amount_in_receivable_currency"]
        refund["seller_payable_breakdown"]["net_amount_breakdown"] = [{"currency_code": "EUR"}]
        self.assertIsNone(verified_refund(refund, "REFUND-1", "CAPTURE-1", Decimal("10.00")))

    def test_refund_mismatch_is_rejected(self):
        refund = self.refund()
        refund["links"][0]["href"] = "https://api-m.sandbox.paypal.com/v2/payments/captures/OTHER"
        with self.assertRaises(PayPalError):
            verified_refund(refund, "REFUND-1", "CAPTURE-1", Decimal("10.00"))
        refund = self.refund()
        refund["seller_payable_breakdown"]["gross_amount"]["value"] = "9.00"
        with self.assertRaises(PayPalError):
            verified_refund(refund, "REFUND-1", "CAPTURE-1", Decimal("10.00"))
        refund = self.refund()
        refund["status"] = "PENDING"
        with self.assertRaises(PayPalError):
            verified_refund(refund, "REFUND-1", "CAPTURE-1", Decimal("10.00"))
