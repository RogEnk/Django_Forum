from django.test import TestCase

from apps.accounts.models import User


class ThemeTests(TestCase):
    def test_guest_choice_is_kept_in_a_cookie(self):
        response = self.client.post("/settings/theme/", {"theme": "warbird", "next": "/calendar/"})
        self.assertRedirects(response, "/calendar/", fetch_redirect_response=False)
        html = self.client.get("/").content.decode()
        self.assertIn('data-theme="warbird"', html)
        self.assertIn("fonts.googleapis.com/css2?family=Black+Ops+One", html)

    def test_member_choice_is_saved_and_bad_values_ignored(self):
        user = User.objects.create_user("al", "al@example.com", "x")
        self.client.force_login(user)
        self.client.post("/settings/theme/", {"theme": "flightops"})
        user.refresh_from_db()
        self.assertEqual(user.theme, "flightops")
        self.client.post("/settings/theme/", {"theme": "<script>", "next": "https://evil.example/"})
        user.refresh_from_db()
        self.assertEqual(user.theme, "")
        html = self.client.get("/").content.decode()
        self.assertNotIn("data-theme", html)
        self.assertNotIn("fonts.googleapis", html)

    def test_offsite_next_is_refused(self):
        response = self.client.post("/settings/theme/", {"theme": "coldwar", "next": "https://evil.example/"})
        self.assertEqual(response["Location"], "/")
