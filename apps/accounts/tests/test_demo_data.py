import io
import shutil
import tempfile

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from apps.accounts.models import User
from apps.downloads.models import File
from apps.forums.models import Forum, Topic
from apps.gallery.models import Image


class DemoDataTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)

    def test_fills_an_empty_forum(self):
        with override_settings(MEDIA_ROOT=self.media):
            call_command("demo_data", stdout=io.StringIO())
        self.assertEqual(User.objects.count(), 8)
        self.assertTrue(User.objects.get(username="Bluebird").check_password("demo"))
        self.assertGreater(Topic.objects.count(), 5)
        self.assertEqual(Image.objects.count(), 10)
        self.assertEqual(File.objects.filter(is_approved=False).count(), 1)
        self.assertEqual(self.client.get("/").status_code, 200)
        # The staff-only forum is hidden from visitors.
        self.assertNotContains(self.client.get("/"), "Moderators&#x27; lounge")

    def test_refuses_a_forum_with_content(self):
        Forum.objects.create(name="Existing")
        with self.assertRaises(CommandError):
            call_command("demo_data", stdout=io.StringIO())
