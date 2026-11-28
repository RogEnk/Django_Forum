from django.test import TestCase, override_settings


class PoweredByTests(TestCase):
    @override_settings(SHOW_POWERED_BY=True, APP_VERSION="v9.9")
    def test_credit_with_version(self):
        response = self.client.get("/")
        self.assertContains(response, 'href="https://github.com/RogEnk/Djangora"')
        self.assertContains(response, "Djangora v9.9")
        self.assertContains(response, 'href="https://github.com/RogEnk/Djangora/tree/main/docs"')

    @override_settings(SHOW_POWERED_BY=True, APP_VERSION="")
    def test_credit_without_version(self):
        self.assertContains(self.client.get("/"), "Djangora</a>")

    @override_settings(SHOW_POWERED_BY=False)
    def test_credit_hidden(self):
        self.assertNotContains(self.client.get("/"), "Powered by")


class AdminVersionTests(TestCase):
    def setUp(self):
        from apps.accounts.models import User

        self.client.force_login(User.objects.create_superuser("boss", "b@x.com", "x"))

    @override_settings(APP_VERSION="v9.9")
    def test_version_in_admin_header(self):
        self.assertContains(self.client.get("/admin/"), '<span class="admin-version" title="Running version">v9.9</span>')

    @override_settings(APP_VERSION="")
    def test_no_version_in_admin_header(self):
        self.assertNotContains(self.client.get("/admin/"), "admin-version")
