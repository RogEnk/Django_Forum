import tempfile
import time
import shutil
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.donations.models import DonationAdministrator, DonationSettings
from apps.donations.paypal import PayPalError
from apps.donations.secrets import decrypt, encrypt, key_path


class DonationSettingsTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("staff", "staff@example.com", "password")
        self.admin = DonationAdministrator.objects.create(user=self.user)
        self.client.force_login(self.user)
        self.url = reverse("donations:settings")

    def verify_session(self):
        session = self.client.session
        session["donation_verified"] = {"user": self.user.pk, "version": self.admin.version, "at": time.time()}
        session.save()

    def test_requires_named_user_and_recent_passkey(self):
        self.assertRedirects(self.client.get(self.url, secure=True), reverse("donations:access"),
                             fetch_redirect_response=False)
        self.verify_session()
        self.assertEqual(self.client.get(self.url, secure=True).status_code, 200)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.admin.enabled = False
        self.admin.save(update_fields=["enabled"])
        self.assertEqual(self.client.get(self.url, secure=True).status_code, 403)

    def test_admin_navigation_is_only_shown_to_enabled_named_staff(self):
        admin_url = reverse("admin:index")
        access_url = reverse("donations:access")
        self.assertContains(self.client.get(admin_url, secure=True), access_url)
        self.admin.enabled = False
        self.admin.save(update_fields=["enabled"])
        self.assertNotContains(self.client.get(admin_url, secure=True), access_url)

    def test_site_donation_admin_button_is_limited_to_enabled_named_staff(self):
        site_url = reverse("forums:index")
        access_url = reverse("donations:access")
        self.assertContains(self.client.get(site_url, secure=True), f'href="{access_url}">Donation admin</a>')
        self.admin.enabled = False
        self.admin.save(update_fields=["enabled"])
        self.assertNotContains(self.client.get(site_url, secure=True), f'href="{access_url}">Donation admin</a>')
        self.admin.enabled = True
        self.admin.save(update_fields=["enabled"])
        self.user.is_staff = False
        self.user.save(update_fields=["is_staff"])
        self.assertNotContains(self.client.get(site_url, secure=True), f'href="{access_url}">Donation admin</a>')

    def test_navigation_buttons_require_verification_and_appear_on_all_admin_pages(self):
        access = self.client.get(reverse("donations:access"), secure=True)
        settings_url = reverse("donations:settings")
        campaigns_url = reverse("donations:campaigns")
        subscriptions_url = reverse("donations:subscription_history")
        self.assertNotContains(access, f'href="{settings_url}">Donation settings</a>')
        self.verify_session()
        for url in (reverse("donations:access"), settings_url, campaigns_url, subscriptions_url):
            response = self.client.get(url, secure=True)
            for target, label in ((settings_url, "Donation settings"), (campaigns_url, "Annual targets"),
                                  (subscriptions_url, "Subscriptions")):
                self.assertContains(response, f'href="{target}">{label}</a>')

    def test_sandbox_connection_test_is_protected_and_reports_failure(self):
        url = reverse("donations:test_sandbox")
        self.assertRedirects(self.client.post(url, secure=True), reverse("donations:access"),
                             fetch_redirect_response=False)
        self.verify_session()
        DonationSettings.objects.create(pk=1)
        with patch("apps.donations.views.SandboxPayPal", side_effect=PayPalError("not configured")):
            response = self.client.post(url, secure=True)
        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        self.assertContains(self.client.get(self.url, secure=True), "PayPal sandbox connection failed")
        with patch("apps.donations.views.SandboxPayPal") as paypal:
            response = self.client.post(url, secure=True)
        paypal.return_value.test_connection.assert_called_once_with()
        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        self.assertContains(self.client.get(self.url, secure=True), "PayPal sandbox authentication succeeded")

    def test_encrypts_secret_and_never_redisplays_it(self):
        with tempfile.TemporaryDirectory() as tmp, override_settings(BASE_DIR=Path(tmp)):
            (Path(tmp) / "data" / "secrets").mkdir(parents=True)
            call_command("donation_create_key")
            with self.assertRaises(CommandError):
                call_command("donation_create_key")
            self.verify_session()
            response = self.client.post(self.url, {
                "mode": "sandbox", "client_id": "client", "client_secret": "secret-value",
                "webhook_id": "webhook", "fee_rate": "", "fee_fixed_usd": "",
            }, secure=True)
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, "secret-value")
            config = DonationSettings.objects.get(pk=1)
            self.assertNotIn(b"secret-value", bytes(config.encrypted_secret))
            self.assertEqual(decrypt(config.encrypted_secret), "secret-value")
            self.assertFalse(config.fee_coverage_enabled)
            self.assertNotContains(self.client.get(self.url, secure=True), "secret-value")

    def test_fee_coverage_requires_fee_configuration(self):
        self.verify_session()
        response = self.client.post(self.url, {
            "mode": "sandbox", "client_id": "client", "client_secret": "",
            "webhook_id": "", "fee_coverage_enabled": "on", "fee_rate": "", "fee_fixed_usd": "",
        }, secure=True)
        self.assertContains(response, "Provide a valid fee rate")
        self.assertFalse(DonationSettings.objects.exists())

    def test_rejects_malformed_provider_ids_without_saving(self):
        self.verify_session()
        response = self.client.post(self.url, {
            "mode": "sandbox", "client_id": "client", "client_secret": "",
            "webhook_id": "WH-EVENT-1", "monthly_plan_id": "Plan ID: P-TEST",
            "fee_rate": "", "fee_fixed_usd": "",
        }, secure=True)
        self.assertFormError(response.context["form"], "webhook_id",
                             "Enter the webhook registration ID, not an event ID or label.")
        self.assertFormError(response.context["form"], "monthly_plan_id",
                             "Enter only the PayPal plan ID, without a label or extra characters.")
        self.assertFalse(DonationSettings.objects.exists())

    def test_missing_encryption_key_fails_without_saving_or_showing_secret(self):
        with tempfile.TemporaryDirectory() as tmp, override_settings(BASE_DIR=Path(tmp)):
            self.verify_session()
            with self.assertLogs("apps.donations.views", level="ERROR"):
                response = self.client.post(self.url, {
                    "mode": "sandbox", "client_id": "client", "client_secret": "secret-value",
                    "webhook_id": "", "fee_rate": "", "fee_fixed_usd": "",
                }, secure=True)
            self.assertEqual(response.status_code, 503)
            self.assertNotContains(response, "secret-value", status_code=503)
            self.assertFalse(DonationSettings.objects.exists())

    def test_separately_backed_up_key_restores_existing_ciphertext(self):
        with tempfile.TemporaryDirectory() as tmp, override_settings(BASE_DIR=Path(tmp)):
            (Path(tmp) / "data" / "secrets").mkdir(parents=True)
            call_command("donation_create_key")
            ciphertext = encrypt("test-secret")
            backup = Path(tmp) / "separate-key-backup"
            shutil.copyfile(key_path(), backup)
            key_path().unlink()
            shutil.copyfile(backup, key_path())
            key_path().chmod(0o600)
            self.assertEqual(decrypt(ciphertext), "test-secret")
