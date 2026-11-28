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


class AdminThemeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("boss", "boss@example.com", "x")
        self.client.force_login(self.user)

    def test_admin_is_named_djangora(self):
        html = self.client.get("/admin/").content.decode()
        self.assertIn("Djangora administration", html)
        self.assertIn("<title>Site administration | Djangora site admin</title>", html)
        self.assertNotIn("Django administration", html)

    def test_admin_follows_the_member_theme(self):
        html = self.client.get("/admin/").content.decode()
        self.assertIn("admin-theme-classic", html)
        self.assertIn('id="admin-theme-picker"', html)
        self.user.theme = "warbird"
        self.user.save(update_fields=["theme"])
        html = self.client.get("/admin/accounts/user/").content.decode()
        self.assertIn("admin-theme-warbird", html)
        self.assertIn('<option value="warbird" selected>', html)
        self.assertIn("fonts.googleapis.com/css2?family=Black+Ops+One", html)

    def test_admin_picker_saves_to_the_profile(self):
        response = self.client.post("/settings/theme/", {"theme": "coldwar", "next": "/admin/"})
        self.assertRedirects(response, "/admin/", fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertEqual(self.user.theme, "coldwar")
        self.assertIn("admin-theme-coldwar", self.client.get("/admin/").content.decode())
        # And the site picks up the same choice.
        self.assertIn('data-theme="coldwar"', self.client.get("/").content.decode())

    def test_login_page_uses_the_guest_cookie(self):
        self.client.logout()
        self.client.cookies["theme"] = "barnstormer"
        html = self.client.get("/admin/login/").content.decode()
        self.assertIn("admin-theme-barnstormer", html)
        self.assertIn("Djangora administration", html)
