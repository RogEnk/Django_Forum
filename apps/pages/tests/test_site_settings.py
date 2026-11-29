from datetime import datetime, timezone as dt_timezone
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.pages import site_settings
from apps.pages.models import SiteSettings

CHANGE_URL = "/admin/pages/sitesettings/1/change/"


class SiteSettingsTestCase(TestCase):
    def setUp(self):
        site_settings.clear_cache()
        self.addCleanup(site_settings.clear_cache)


class ValuesTests(SiteSettingsTestCase):
    @override_settings(SITE_NAME="From settings", TOPIC_EMAILS="all")
    def test_defaults_come_from_settings(self):
        values = site_settings.get()
        self.assertEqual(values.SITE_NAME, "From settings")
        self.assertEqual(values.TOPIC_EMAILS, "all")

    @override_settings(SITE_NAME="From settings", STOPFORUMSPAM=True, BLOCKED_EMAIL_DOMAINS=[])
    def test_admin_values_win_over_defaults(self):
        SiteSettings.objects.create(
            site_name="From admin", stopforumspam=False, blocked_email_domains="spam.example\njunk.example",
            old_urls="https://old.example.com/forums\nhttp://old.example.com/forums", digest_hour=None,
        )
        values = site_settings.get()
        self.assertEqual(values.SITE_NAME, "From admin")
        self.assertIs(values.STOPFORUMSPAM, False)
        self.assertEqual(values.BLOCKED_EMAIL_DOMAINS, ["spam.example", "junk.example"])
        self.assertEqual(values.OLD_URLS, ["https://old.example.com/forums", "http://old.example.com/forums"])

    @override_settings(SITE_NAME="Forums")
    def test_empty_admin_field_uses_the_default(self):
        SiteSettings.objects.create(site_name="")
        self.assertEqual(site_settings.get().SITE_NAME, "Forums")

    @override_settings(TOPIC_EMAILS="staff")
    def test_env_wins_over_admin(self):
        SiteSettings.objects.create(topic_emails="all")
        with mock.patch.dict("os.environ", {"TOPIC_EMAILS": "staff"}):
            self.assertEqual(site_settings.get().TOPIC_EMAILS, "staff")
        # An empty variable in .env doesn't count as set.
        with mock.patch.dict("os.environ", {"TOPIC_EMAILS": ""}):
            self.assertEqual(site_settings.get().TOPIC_EMAILS, "all")

    @override_settings(SITE_NAME="Forums")
    def test_site_name_on_pages(self):
        SiteSettings.objects.create(site_name="Danger Club")
        self.assertContains(self.client.get("/"), "Danger Club")

    @override_settings(TIME_ZONE="UTC")
    def test_time_zone_from_admin(self):
        SiteSettings.objects.create(time_zone="America/Chicago")
        site_settings.activate_time_zone()
        self.addCleanup(timezone.deactivate)
        noon_utc = datetime(2026, 1, 15, 12, tzinfo=dt_timezone.utc)
        self.assertEqual(timezone.localtime(noon_utc).hour, 6)


class AdminPageTests(SiteSettingsTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(User.objects.create_superuser("boss", "b@x.com", "x"))

    def test_list_goes_straight_to_the_page(self):
        self.assertRedirects(self.client.get("/admin/pages/sitesettings/"), CHANGE_URL)

    @override_settings(SITE_NAME="Forums Default")
    def test_page_shows_values_in_effect(self):
        self.assertContains(self.client.get(CHANGE_URL), 'value="Forums Default"')

    def _form(self, **changes):
        response = self.client.get(CHANGE_URL)
        form = response.context["adminform"].form
        data = {}
        for name, field in form.fields.items():
            value = form[name].value()
            if value is None or field.disabled:
                continue
            if isinstance(value, bool):
                if value:
                    data[name] = "on"
                continue
            data[name] = value
        data.update(changes)
        return data

    def test_save(self):
        response = self.client.post(CHANGE_URL, self._form(site_name="Saved Name", topic_emails="off"))
        self.assertEqual(response.status_code, 302)
        row = SiteSettings.objects.get()
        self.assertEqual(row.site_name, "Saved Name")
        self.assertEqual(site_settings.get().TOPIC_EMAILS, "off")

    def test_field_set_in_env_is_locked(self):
        with mock.patch.dict("os.environ", {"TOPIC_EMAILS": "staff"}), override_settings(TOPIC_EMAILS="staff"):
            page = self.client.get(CHANGE_URL)
            self.assertContains(page, "TOPIC_EMAILS is set in .env")
            self.assertTrue(page.context["adminform"].form.fields["topic_emails"].disabled)
            self.client.post(CHANGE_URL, {**self._form(site_name="X"), "topic_emails": "all"})
        # The locked field isn't saved; the env value stays in charge.
        self.assertIsNone(SiteSettings.objects.get().topic_emails)
