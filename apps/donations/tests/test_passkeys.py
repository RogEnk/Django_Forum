import json
import time
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from webauthn.helpers import bytes_to_base64url

from apps.donations.models import DonationAdministrator, DonationPasskey


class DonationPasskeyTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("staff", "staff@example.com", "password")
        self.client.force_login(self.user)

    def post_json(self, name, data):
        return self.client.post(reverse("donations:" + name), json.dumps(data), content_type="application/json", secure=True)

    def enroll_code(self):
        output = StringIO()
        call_command("donation_enroll", "staff", stdout=output)
        return output.getvalue().strip().splitlines()[-1]

    def test_unlisted_superuser_cannot_access(self):
        self.assertEqual(self.client.get(reverse("donations:access"), secure=True).status_code, 403)
        self.assertEqual(self.post_json("authentication_options", {}).status_code, 403)

    def test_enrollment_code_is_single_use_and_registration_requires_verification(self):
        token = self.enroll_code()
        options = self.post_json("registration_options", {"token": token})
        self.assertEqual(options.status_code, 200)
        self.assertEqual(self.post_json("registration_options", {"token": token}).status_code, 403)
        with patch("apps.donations.views.verify_registration_response") as verify:
            verify.return_value = SimpleNamespace(credential_id=b"id", credential_public_key=b"key", sign_count=0)
            response = self.post_json("registration_finish", {"id": "aWQ"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(verify.call_args.kwargs["require_user_verification"])
        self.assertEqual(verify.call_args.kwargs["expected_origin"], "https://testserver")
        self.assertEqual(DonationPasskey.objects.count(), 1)
        self.assertEqual(self.post_json("registration_finish", {"id": "aWQ"}).status_code, 403)

    def test_authentication_rejects_replay_and_operator_reauthorization_invalidates_session(self):
        self.enroll_code()
        admin = DonationAdministrator.objects.get(user=self.user)
        DonationPasskey.objects.create(administrator=admin, credential_id=b"id", public_key=b"key")
        self.assertEqual(self.post_json("authentication_options", {}).status_code, 200)
        with patch("apps.donations.views.verify_authentication_response") as verify:
            verify.return_value = SimpleNamespace(new_sign_count=1)
            response = self.post_json("authentication_finish", {"id": bytes_to_base64url(b"id")})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(verify.call_args.kwargs["require_user_verification"])
        self.assertEqual(self.post_json("authentication_finish", {"id": bytes_to_base64url(b"id")}).status_code, 403)
        session = self.client.session
        self.assertEqual(session["donation_verified"]["version"], admin.version)
        self.enroll_code()
        admin.refresh_from_db()
        self.assertNotEqual(session["donation_verified"]["version"], admin.version)

    def test_insecure_origin_is_rejected(self):
        self.enroll_code()
        self.assertEqual(self.client.get(reverse("donations:access")).status_code, 403)
        response = self.client.post(
            reverse("donations:registration_options"), json.dumps({"token": "invalid"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)

    def test_invalid_registration_response_cannot_be_replayed(self):
        token = self.enroll_code()
        self.assertEqual(self.post_json("registration_options", {"token": token}).status_code, 200)
        self.assertEqual(self.post_json("registration_finish", {"id": "invalid"}).status_code, 403)
        self.assertEqual(self.post_json("registration_finish", {"id": "invalid"}).status_code, 403)
        self.assertFalse(DonationPasskey.objects.exists())

    def test_operator_revocation_removes_access_and_existing_passkeys(self):
        self.enroll_code()
        admin = DonationAdministrator.objects.get(user=self.user)
        DonationPasskey.objects.create(administrator=admin, credential_id=b"id", public_key=b"key")
        session = self.client.session
        session["donation_verified"] = {"user": self.user.pk, "version": admin.version, "at": time.time()}
        session.save()
        call_command("donation_revoke", "staff", stdout=StringIO())
        admin.refresh_from_db()
        self.assertFalse(admin.enabled)
        self.assertFalse(admin.passkeys.exists())
        self.assertFalse(admin.enrollment_hash)
        self.assertEqual(self.client.get(reverse("donations:access"), secure=True).status_code, 403)

    def test_enrollment_audit_log_does_not_contain_code(self):
        output = StringIO()
        with self.assertLogs("apps.donations.management.commands.donation_enroll", level="INFO") as logs:
            call_command("donation_enroll", "staff", stdout=output)
        code = output.getvalue().strip().splitlines()[-1]
        self.assertNotIn(code, "\n".join(logs.output))
