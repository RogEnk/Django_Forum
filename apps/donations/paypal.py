import base64
import json
import re
from decimal import Decimal, InvalidOperation
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from cryptography.fernet import InvalidToken
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import DonationSettings
from .secrets import decrypt


API_URLS = {
    DonationSettings.SANDBOX: "https://api-m.sandbox.paypal.com",
    DonationSettings.LIVE: "https://api-m.paypal.com",
}
SANDBOX_URL = API_URLS[DonationSettings.SANDBOX]
# Where PayPal sends donors to approve a payment, and the API hosts that
# PayPal's own links point at, for each environment. Links to any other host
# are refused, so a sandbox link can never be used in live mode or the reverse.
APPROVAL_HOSTS = {
    DonationSettings.SANDBOX: ("www.sandbox.paypal.com",),
    DonationSettings.LIVE: ("www.paypal.com",),
}
API_HOSTS = {
    DonationSettings.SANDBOX: ("api-m.sandbox.paypal.com", "api.sandbox.paypal.com"),
    DonationSettings.LIVE: ("api-m.paypal.com", "api.paypal.com"),
}
MAX_RESPONSE_BYTES = 1024 * 1024
IDENTIFIER = re.compile(r"^[A-Za-z0-9-]{1,100}$")
USD_VALUE = re.compile(r"^[0-9]{1,10}(?:\.[0-9]{1,2})?$")
WEBHOOK_ERROR_CODES = frozenset({
    "INVALID_REQUEST", "MALFORMED_REQUEST_JSON", "VALIDATION_ERROR",
    "INVALID_PARAMETER_SYNTAX", "INVALID_PARAMETER_VALUE", "INVALID_STRING_LENGTH",
    "INVALID_VALUE", "MISSING_REQUIRED_FIELD", "MISSING_REQUIRED_PARAMETER",
})
WEBHOOK_ERROR_FIELDS = frozenset({
    "auth_algo", "cert_url", "transmission_id", "transmission_sig",
    "transmission_time", "webhook_id", "webhook_event",
})


class PayPalError(Exception):
    def __init__(self, message, *, log_reason="unspecified"):
        super().__init__(message)
        self.log_reason = log_reason


class WebhookVerificationError(PayPalError):
    pass


WEBHOOK_VERIFY_URLS = frozenset(url + "/v1/notifications/verify-webhook-signature" for url in API_URLS.values())


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _identifier(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise PayPalError("Invalid PayPal identifier.", log_reason="invalid_identifier")
    return value


def approval_link(response, environment=DonationSettings.SANDBOX):
    links = response.get("links") if isinstance(response, dict) else None
    if not isinstance(links, list):
        raise PayPalError("PayPal did not provide an approval link.")
    for link in links:
        if not isinstance(link, dict) or link.get("rel") not in ("approve", "payer-action"):
            continue
        url = link.get("href")
        if not isinstance(url, str) or len(url) > 2048:
            continue
        try:
            parts = urlsplit(url)
            if (parts.scheme == "https" and parts.hostname in APPROVAL_HOSTS[environment]
                    and parts.port in (None, 443) and parts.username is None and parts.password is None):
                return url
        except ValueError:
            continue
    raise PayPalError("PayPal did not provide a valid approval link.")


def _webhook_error_detail(exc):
    try:
        body = exc.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            return "detail_unavailable"
        data = json.loads(body)
    except (HTTPException, OSError, ValueError, UnicodeDecodeError):
        return "detail_unavailable"
    if not isinstance(data, dict):
        return "detail_unavailable"
    codes = set()
    fields = set()
    name = data.get("name")
    if isinstance(name, str) and name in WEBHOOK_ERROR_CODES:
        codes.add(name.lower())
    details = data.get("details")
    if isinstance(details, list):
        for detail in details:
            if not isinstance(detail, dict):
                continue
            issue = detail.get("issue")
            if isinstance(issue, str) and issue in WEBHOOK_ERROR_CODES:
                codes.add(issue.lower())
            field = detail.get("field")
            if isinstance(field, str):
                root = field.lstrip("/").split("/", 1)[0]
                if root in WEBHOOK_ERROR_FIELDS:
                    fields.add(root)
    parts = sorted(codes) + [f"field_{field}" for field in sorted(fields)]
    return "_".join(parts) if parts else "detail_unavailable"


def _response(request):
    try:
        with build_opener(_NoRedirect()).open(request, timeout=15) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise PayPalError("PayPal response was too large.", log_reason="response_too_large")
    except HTTPError as exc:
        reason = f"paypal_http_{exc.code}"
        if exc.code == 400 and request.full_url in WEBHOOK_VERIFY_URLS:
            reason += "_" + _webhook_error_detail(exc)
        raise PayPalError(f"PayPal returned HTTP {exc.code}.", log_reason=reason) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise PayPalError("Could not reach PayPal.", log_reason="network_unavailable") from exc
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError) as exc:
        raise PayPalError("PayPal returned an invalid response.", log_reason="invalid_response") from exc
    if not isinstance(data, dict):
        raise PayPalError("PayPal returned an invalid response.", log_reason="invalid_response")
    return data


class PayPal:
    """PayPal's REST API, in the environment (sandbox or live) chosen in the settings."""

    def __init__(self, config):
        if config.mode not in API_URLS:
            raise PayPalError("Unknown PayPal environment.", log_reason="invalid_environment")
        if not config.client_id or not config.encrypted_secret:
            raise PayPalError("PayPal credentials are not configured.", log_reason="missing_credentials")
        try:
            secret = decrypt(config.encrypted_secret)
        except (ImproperlyConfigured, InvalidToken, UnicodeDecodeError) as exc:
            raise PayPalError("PayPal credentials could not be decrypted.", log_reason="credentials_unavailable") from exc
        self.environment = config.mode
        self.base_url = API_URLS[config.mode]
        self.client_id = config.client_id
        self.secret = secret
        self.webhook_id = config.webhook_id
        self._access_token = None

    def _token(self):
        if self._access_token is None:
            credentials = f"{self.client_id}:{self.secret}".encode("utf-8")
            request = Request(
                self.base_url + "/v1/oauth2/token", data=b"grant_type=client_credentials",
                headers={
                    "Authorization": "Basic " + base64.b64encode(credentials).decode("ascii"),
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Accept": "application/json",
                }, method="POST",
            )
            token = _response(request).get("access_token")
            if not isinstance(token, str) or not token:
                raise PayPalError("PayPal returned an invalid access token.", log_reason="invalid_access_token")
            self._access_token = token
        return self._access_token

    def test_connection(self):
        self._token()

    def _post(self, path, body, request_id=None):
        headers = {
            "Authorization": "Bearer " + self._token(),
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Prefer": "return=representation",
        }
        if request_id is not None:
            headers["PayPal-Request-Id"] = _identifier(request_id)
        request = Request(
            self.base_url + path, data=json.dumps(body).encode("utf-8"),
            headers=headers, method="POST",
        )
        return _response(request)

    def _get(self, path, params=None):
        if params:
            path += "?" + urlencode(params)
        request = Request(
            self.base_url + path,
            headers={"Authorization": "Bearer " + self._token(), "Accept": "application/json"},
            method="GET",
        )
        return _response(request)

    def create_order(self, amount, reference, request_id, return_url, cancel_url):
        _donation_amount(amount)
        _identifier(request_id)
        return self._post("/v2/checkout/orders", {
            "intent": "CAPTURE",
            "purchase_units": [{
                "reference_id": _identifier(reference),
                "amount": {"currency_code": "USD", "value": format(amount, ".2f")},
            }],
            "payment_source": {"paypal": {"experience_context": {
                "shipping_preference": "NO_SHIPPING",
                "return_url": return_url,
                "cancel_url": cancel_url,
            }}},
        }, request_id)

    def capture_order(self, order_id, request_id):
        return self._post(f"/v2/checkout/orders/{_identifier(order_id)}/capture", {}, _identifier(request_id))

    def get_order(self, order_id):
        return self._get(f"/v2/checkout/orders/{_identifier(order_id)}")

    def get_refund(self, refund_id):
        return self._get(f"/v2/payments/refunds/{_identifier(refund_id)}")

    def create_subscription(self, plan_id, amount, reference, request_id, return_url, cancel_url):
        _donation_amount(amount)
        _identifier(request_id)
        _identifier(reference)
        plan_id = _identifier(plan_id)
        plan = self._get(f"/v1/billing/plans/{plan_id}")
        _validate_monthly_plan(plan, plan_id)
        return self._post("/v1/billing/subscriptions", {
            "plan_id": plan_id,
            "custom_id": _identifier(reference),
            "plan": {"billing_cycles": [{
                "sequence": 1,
                "pricing_scheme": {"fixed_price": {"currency_code": "USD", "value": format(amount, ".2f")}},
            }]},
            "application_context": {
                "shipping_preference": "NO_SHIPPING", "user_action": "SUBSCRIBE_NOW",
                "return_url": return_url, "cancel_url": cancel_url,
            },
        }, request_id)

    def subscription_transactions(self, subscription_id, start_time, end_time):
        return self._get(f"/v1/billing/subscriptions/{_identifier(subscription_id)}/transactions", {
            "start_time": start_time, "end_time": end_time,
        })

    def get_subscription(self, subscription_id):
        return self._get(f"/v1/billing/subscriptions/{_identifier(subscription_id)}", {"fields": "plan"})

    def search_transactions(self, start_date, end_date, page=1):
        """One page of the account's transaction history (at most 31 days).

        Needs the "Transaction search" feature ticked on the REST app in
        PayPal's developer dashboard. Covers the last three years; new
        transactions can take up to three hours to show.
        """
        return self._get("/v1/reporting/transactions", {
            "start_date": start_date, "end_date": end_date, "fields": "transaction_info",
            "page_size": 500, "page": page,
        })

    def verify_webhook(self, headers, event):
        if not self.webhook_id:
            raise PayPalError("The PayPal webhook ID is not configured.", log_reason="missing_webhook_id")
        fields = {
            "auth_algo": "PAYPAL-AUTH-ALGO",
            "cert_url": "PAYPAL-CERT-URL",
            "transmission_id": "PAYPAL-TRANSMISSION-ID",
            "transmission_sig": "PAYPAL-TRANSMISSION-SIG",
            "transmission_time": "PAYPAL-TRANSMISSION-TIME",
        }
        values = {key: headers.get(header) for key, header in fields.items()}
        if any(not isinstance(value, str) or not value for value in values.values()) or not isinstance(event, dict):
            raise PayPalError("PayPal webhook verification data is missing.", log_reason="missing_verification_data")
        try:
            self._token()
        except PayPalError as exc:
            raise PayPalError(str(exc), log_reason=f"oauth_{exc.log_reason}") from exc
        try:
            result = self._post("/v1/notifications/verify-webhook-signature", {
                **values, "webhook_id": self.webhook_id, "webhook_event": event,
            })
        except PayPalError as exc:
            raise PayPalError(str(exc), log_reason=f"webhook_api_{exc.log_reason}") from exc
        if result.get("verification_status") != "SUCCESS":
            raise WebhookVerificationError("PayPal webhook signature verification failed.")


def _usd_amount(data):
    if not isinstance(data, dict) or data.get("currency_code") != "USD":
        raise PayPalError("PayPal returned an unexpected currency.")
    value = data.get("value")
    if not isinstance(value, str) or not USD_VALUE.fullmatch(value):
        raise PayPalError("PayPal returned an invalid amount.")
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise PayPalError("PayPal returned an invalid amount.") from exc
    if not amount.is_finite() or amount < 0 or amount.as_tuple().exponent < -2:
        raise PayPalError("PayPal returned an invalid amount.")
    return amount


def _donation_amount(amount):
    if (
        not isinstance(amount, Decimal) or not amount.is_finite() or amount <= 0
        or amount.as_tuple().exponent < -2 or amount >= Decimal("10000000000")
    ):
        raise PayPalError("Invalid donation amount.")


def refund_capture_id(response, environment=DonationSettings.SANDBOX):
    links = response.get("links") if isinstance(response, dict) else None
    if not isinstance(links, list):
        return None
    up_links = [link for link in links if isinstance(link, dict) and link.get("rel") == "up"]
    if not up_links:
        return None
    capture_id = None
    for link in up_links:
        href = link.get("href")
        if not isinstance(href, str):
            raise PayPalError("PayPal refund capture link is invalid.")
        match = None
        try:
            parts = urlsplit(href)
            match = re.fullmatch(r"/v2/payments/captures/([A-Za-z0-9-]{1,100})", parts.path)
            valid = (
                parts.scheme == "https" and parts.hostname in API_HOSTS[environment]
                and parts.port in (None, 443) and parts.username is None and parts.password is None
                and match is not None and not parts.query and not parts.fragment
            )
        except ValueError:
            valid = False
        if not valid or match is None:
            raise PayPalError("PayPal refund capture link is invalid.")
        linked_id = match.group(1)
        if capture_id is not None and linked_id != capture_id:
            raise PayPalError("PayPal refund capture links do not match.")
        capture_id = linked_id
    return capture_id


def verified_refund(response, refund_id, capture_id, captured_amount, environment=DonationSettings.SANDBOX):
    if not isinstance(response, dict) or response.get("id") != refund_id or response.get("status") != "COMPLETED":
        raise PayPalError("PayPal refund has not been verified.")
    linked_id = refund_capture_id(response, environment)
    if linked_id is None:
        return None
    if linked_id != _identifier(capture_id):
        raise PayPalError("PayPal refund does not match the capture.")
    breakdown = response.get("seller_payable_breakdown")
    if not isinstance(breakdown, dict) or response.get("amount") is None or breakdown.get("gross_amount") is None:
        return None
    gross = _usd_amount(response["amount"])
    if gross <= 0 or gross > captured_amount or _usd_amount(breakdown["gross_amount"]) != gross:
        raise PayPalError("PayPal refund amount does not match the capture.")
    receivable = breakdown.get("net_amount_in_receivable_currency")
    if receivable is None and breakdown.get("net_amount_breakdown"):
        return None
    net = receivable if receivable is not None else breakdown.get("net_amount")
    if not isinstance(net, dict) or net.get("currency_code") != "USD":
        return None
    debit = _usd_amount(net)
    if debit > gross:
        raise PayPalError("PayPal refund debit exceeds the refunded amount.")
    return -debit


def _validate_monthly_plan(plan, expected_id):
    if not isinstance(plan, dict) or plan.get("id") != expected_id or plan.get("status") != "ACTIVE":
        raise PayPalError("PayPal monthly plan is not active.")
    cycles = plan.get("billing_cycles")
    if not isinstance(cycles, list) or len(cycles) != 1 or not isinstance(cycles[0], dict):
        raise PayPalError("PayPal plan must have one regular monthly billing cycle.")
    cycle = cycles[0]
    frequency = cycle.get("frequency")
    if (
        cycle.get("tenure_type") != "REGULAR" or cycle.get("sequence") != 1
        or cycle.get("total_cycles") != 0 or not isinstance(frequency, dict)
        or frequency.get("interval_unit") != "MONTH" or frequency.get("interval_count") != 1
    ):
        raise PayPalError("PayPal plan must have one indefinite monthly billing cycle.")
    pricing = cycle.get("pricing_scheme")
    if not isinstance(pricing, dict) or "tiers" in pricing or _usd_amount(pricing.get("fixed_price")) <= 0:
        raise PayPalError("PayPal plan must use fixed USD pricing.")
    preferences = plan.get("payment_preferences")
    if not isinstance(preferences, dict):
        raise PayPalError("PayPal plan payment preferences are missing.")
    if preferences.get("setup_fee") is not None and _usd_amount(preferences["setup_fee"]) != 0:
        raise PayPalError("PayPal plan must not charge a setup fee.")
    taxes = plan.get("taxes")
    if taxes is not None:
        if not isinstance(taxes, dict):
            raise PayPalError("PayPal plan taxes are invalid.")
        try:
            percentage = Decimal(taxes.get("percentage", ""))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise PayPalError("PayPal plan taxes are invalid.") from exc
        if not percentage.is_finite() or percentage != 0:
            raise PayPalError("PayPal plan must not add taxes.")


def verified_capture(order, expected_order_id, expected_amount, expected_reference=None):
    if not isinstance(order, dict) or order.get("id") != expected_order_id or order.get("status") != "COMPLETED":
        raise PayPalError("PayPal order is not completed or does not match.")
    units = order.get("purchase_units")
    if not isinstance(units, list) or len(units) != 1 or not isinstance(units[0], dict):
        raise PayPalError("PayPal order has unexpected purchase units.")
    if expected_reference is not None and units[0].get("reference_id") != expected_reference:
        raise PayPalError("PayPal order reference does not match the donation.")
    payments = units[0].get("payments")
    captures = payments.get("captures") if isinstance(payments, dict) else None
    if not isinstance(captures, list) or len(captures) != 1 or not isinstance(captures[0], dict):
        raise PayPalError("PayPal order has unexpected captures.")
    capture = captures[0]
    capture_id = _identifier(capture.get("id"))
    if capture.get("status") != "COMPLETED" or _usd_amount(capture.get("amount")) != expected_amount:
        raise PayPalError("PayPal capture does not match the donation.")
    breakdown = capture.get("seller_receivable_breakdown")
    fee = net = None
    if isinstance(breakdown, dict) and breakdown.get("paypal_fee") and breakdown.get("net_amount"):
        reported_fee = _usd_amount(breakdown["paypal_fee"])
        reported_net = _usd_amount(breakdown["net_amount"])
        if reported_fee + reported_net != expected_amount:
            raise PayPalError("PayPal capture totals do not match.")
        receivable = breakdown.get("receivable_amount")
        if receivable is None and not breakdown.get("exchange_rate"):
            fee, net = reported_fee, reported_net
        elif isinstance(receivable, dict) and receivable.get("currency_code") == "USD":
            fee, net = reported_fee, _usd_amount(receivable)
    value = capture.get("create_time")
    try:
        paid_at = parse_datetime(value) if isinstance(value, str) else None
    except ValueError as exc:
        raise PayPalError("PayPal capture time is invalid.") from exc
    if expected_reference is not None and (paid_at is None or timezone.is_naive(paid_at)):
        raise PayPalError("PayPal capture time is missing or invalid.")
    return {"id": capture_id, "gross_usd": expected_amount, "fee_usd": fee, "net_usd": net, "paid_at": paid_at}
