import io
import json
import time
from datetime import timedelta
from unittest import mock

from django.core import mail, signing
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts import spam
from apps.accounts.models import MemberGroup, User


def signup_data(**overrides):
    """A sign-up form as a person would send it: the form was shown a minute ago."""
    data = {
        "username": "newbie", "email": "newbie@example.com",
        "password1": "a-long-pass-123", "password2": "a-long-pass-123",
        "website": "", "started": signing.dumps(time.time() - 60, salt=spam.FORM_SALT),
    }
    data.update(overrides)
    return data


def sfs_reply(email_appears=0, ip_appears=0, confidence=90.0):
    body = {"success": 1, "emailhash": {"appears": email_appears, "confidence": confidence},
            "ip": {"appears": ip_appears, "confidence": confidence}}
    return mock.patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(body).encode()))


@override_settings(STOPFORUMSPAM=False)
class SignupSpamTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        MemberGroup.objects.create(name="Members", is_default=True)

    def test_confirmation_email_activates_account(self):
        response = self.client.post("/register/", signup_data())
        self.assertRedirects(response, "/register/check-email/")
        user = User.objects.get(username="newbie")
        self.assertFalse(user.is_active)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(len(mail.outbox), 1)
        link = next(line for line in mail.outbox[0].body.splitlines() if "/register/confirm/" in line)
        path = link.split("testserver", 1)[1]
        self.assertRedirects(self.client.get(path), "/")
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        # The link works once.
        self.client.post("/logout/")
        self.assertEqual(self.client.get(path).status_code, 400)

    def test_unconfirmed_login_explains_and_resend_works(self):
        self.client.post("/register/", signup_data())
        response = self.client.post("/login/", {"username": "newbie", "password": "a-long-pass-123"})
        self.assertContains(response, "confirm your email address first")
        # Wrong password gets the usual message, not a hint.
        response = self.client.post("/login/", {"username": "newbie", "password": "wrong-pass"})
        self.assertNotContains(response, "confirm your email")
        mail.outbox.clear()
        self.assertRedirects(self.client.post("/register/resend/", {"email": "NEWBIE@example.com"}),
                             "/register/check-email/")
        self.assertEqual(len(mail.outbox), 1)
        self.client.post("/register/resend/", {"email": "nobody@example.com"})
        self.assertEqual(len(mail.outbox), 1)

    def test_mail_failure_creates_no_account(self):
        with mock.patch("apps.accounts.confirmation.send_mail", side_effect=OSError("SMTP down")), \
                self.assertLogs("apps.accounts.views", "ERROR"):
            response = self.client.post("/register/", signup_data())
        self.assertContains(response, "send the confirmation email just now", status_code=503)
        self.assertFalse(User.objects.exists())
        self.assertRedirects(self.client.post("/register/", signup_data()), "/register/check-email/")

    def test_honeypot_and_too_fast(self):
        for data in (signup_data(website="http://spam.example"),
                     signup_data(started=signing.dumps(time.time(), salt=spam.FORM_SALT)),
                     signup_data(started="forged")):
            response = self.client.post("/register/", data)
            self.assertContains(response, "looks like spam")
        self.assertFalse(User.objects.exists())

    @override_settings(BLOCKED_EMAIL_DOMAINS=["junk.example"])
    def test_disposable_and_blocked_domains(self):
        for email in ("x@mailinator.com", "x@sub.mailinator.com", "x@junk.example"):
            response = self.client.post("/register/", signup_data(email=email))
            self.assertContains(response, "permanent email address", msg_prefix=email)
        with self.settings(BLOCK_DISPOSABLE_EMAIL=False):
            self.assertFalse(spam.is_blocked_domain("x@mailinator.com"))
        self.assertFalse(spam.is_blocked_domain("x@gmail.com"))

    @override_settings(STOPFORUMSPAM=True)
    def test_stopforumspam_listed_email_or_ip_is_refused(self):
        with sfs_reply(email_appears=1) as urlopen:
            response = self.client.post("/register/", signup_data(), REMOTE_ADDR="203.0.113.9")
        self.assertContains(response, "looks like spam")
        url = urlopen.call_args[0][0]
        self.assertIn("ip=203.0.113.9", url)
        self.assertNotIn("newbie", url)  # only a hash of the email is sent
        with sfs_reply(ip_appears=1):
            self.assertContains(self.client.post("/register/", signup_data()), "looks like spam")
        self.assertFalse(User.objects.exists())

    @override_settings(STOPFORUMSPAM=True)
    def test_stopforumspam_low_confidence_or_outage_allows(self):
        with sfs_reply(ip_appears=1, confidence=5.0):
            self.assertRedirects(self.client.post("/register/", signup_data()), "/register/check-email/")
        with mock.patch("urllib.request.urlopen", side_effect=OSError("down")):
            self.assertRedirects(self.client.post("/register/", signup_data(username="two", email="two@example.com")),
                                 "/register/check-email/")

    def test_purge_unconfirmed(self):
        old = timezone.now() - timedelta(days=10)
        User.objects.create_user("bot", "bot@example.com", "x", is_active=False, date_joined=old)
        User.objects.create_user("fresh", "fresh@example.com", "x", is_active=False)
        User.objects.create_user("banned", "b@example.com", "x", is_active=False, date_joined=old,
                                 last_login=old)
        User.objects.create(username="imported", email="i@example.com", is_active=False, date_joined=old, ipb_id=5)
        call_command("purge_unconfirmed", stdout=io.StringIO())
        self.assertTrue(User.objects.filter(username="bot").exists())
        call_command("purge_unconfirmed", "--apply", stdout=io.StringIO())
        self.assertEqual(set(User.objects.values_list("username", flat=True)), {"fresh", "banned", "imported"})
