import bcrypt
from django.core import mail
from django.test import TestCase, override_settings

from apps.accounts.models import MemberGroup, User

from .test_signup_spam import signup_data


class AccountViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.members = MemberGroup.objects.create(name="Members", is_default=True)

    @override_settings(REGISTRATION_EMAIL_CONFIRM=False, STOPFORUMSPAM=False)
    def test_register_joins_default_group_and_signs_in(self):
        response = self.client.post("/register/", signup_data(username="newbie", email="n@example.com"))
        self.assertRedirects(response, "/")
        user = User.objects.get(username="newbie")
        self.assertEqual(user.primary_group, self.members)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_register_rejects_name_differing_only_in_case(self):
        User.objects.create_user("Alice", "a@example.com", "x")
        response = self.client.post("/register/", signup_data(username="alice", email="b@example.com"))
        self.assertContains(response, "already taken")

    def test_imported_member_signs_in_by_name_any_case_or_email(self):
        hashed = bcrypt.hashpw(b"oldpass99", bcrypt.gensalt(rounds=4)).decode()
        User.objects.create(username="Old Timer", email="old@example.com", password=f"ipb_bcrypt${hashed}")
        for login in ("old timer", "OLD@example.com"):
            response = self.client.post("/login/", {"username": login, "password": "oldpass99"})
            self.assertRedirects(response, "/", msg_prefix=login)
            self.client.post("/logout/")
        response = self.client.post("/login/", {"username": "Old Timer", "password": "nope"})
        self.assertEqual(response.status_code, 200)

    def test_password_reset_sends_email(self):
        User.objects.create_user("bob", "bob@example.com", "x")
        self.client.post("/password-reset/", {"email": "bob@example.com"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/password-reset/", mail.outbox[0].body)

    def test_profile_and_old_ipb_link(self):
        user = User.objects.create_user("Ada Byron", "r@example.com", "x", ipb_id=42)
        self.assertEqual(user.get_absolute_url(), f"/members/{user.pk}-ada-byron/")
        self.assertContains(self.client.get(user.get_absolute_url()), "Ada Byron")
        response = self.client.get("/profile/42-ada-byron/")
        self.assertRedirects(response, user.get_absolute_url(), status_code=301)

    def test_edit_profile_sanitises_signature(self):
        user = User.objects.create_user("carol", "c@example.com", "x")
        self.client.force_login(user)
        self.client.post("/settings/profile/", {
            "email": "c@example.com", "title": "Regular",
            "signature": "<b>hi</b><script>x()</script>",
        })
        user.refresh_from_db()
        self.assertEqual(user.signature, "<b>hi</b>")
        self.assertEqual(user.title, "Regular")
