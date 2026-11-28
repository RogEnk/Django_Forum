import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from apps.accounts.models import MemberGroup, User
from apps.downloads.models import Category, CategoryPermission, Comment, File, Item
from apps.gallery.tests.test_views import png_upload

MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=MEDIA)
class DownloadsViewTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        guests = MemberGroup.objects.create(name="Guests", is_guest_group=True)
        members = MemberGroup.objects.create(name="Members")
        mods = MemberGroup.objects.create(name="Mods", is_moderator=True)
        cls.cat = Category.objects.create(name="Mods")
        CategoryPermission.objects.create(category=cls.cat, group=guests, can_download=False)
        CategoryPermission.objects.create(category=cls.cat, group=members, can_submit=True, can_comment=True)
        CategoryPermission.objects.create(category=cls.cat, group=mods, can_comment=True)
        cls.secret = Category.objects.create(name="Staff")
        cls.alice = User.objects.create_user("alice", "a@x.com", "x", primary_group=members)
        cls.bob = User.objects.create_user("bob", "b@x.com", "x", primary_group=members)
        cls.mod = User.objects.create_user("mod", "m@x.com", "x", primary_group=mods)
        cls.entry = File.objects.create(category=cls.cat, submitter=cls.alice, title="Skin pack")
        cls.item = Item.objects.create(file=cls.entry, url="https://mirror.example.com/skins.zip", kind=Item.LINK)

    def test_index_and_nav(self):
        r = self.client.get("/files/")
        self.assertContains(r, "Mods")
        self.assertNotContains(r, "Staff")
        self.assertContains(r, 'href="/files/">Downloads</a>')

    def test_nav_hidden_without_categories(self):
        Category.objects.all().delete()
        self.assertNotContains(self.client.get("/"), ">Downloads</a>")

    def test_guest_must_sign_in_to_download(self):
        r = self.client.get(self.entry.get_absolute_url())
        self.assertContains(r, "Sign in</a> to download")
        r = self.client.get(f"/files/file/{self.entry.pk}/download/{self.item.pk}/")
        self.assertRedirects(r, f"/login/?next={self.entry.get_absolute_url()}", fetch_redirect_response=False)

    def test_download_counts_and_redirects(self):
        self.client.force_login(self.bob)
        r = self.client.get(f"/files/file/{self.entry.pk}/download/{self.item.pk}/")
        self.assertRedirects(r, "https://mirror.example.com/skins.zip", fetch_redirect_response=False)
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.download_count, 1)

    def test_ipb_download_link(self):
        self.client.force_login(self.bob)
        r = self.client.get(f"/files/file/{self.entry.pk}-skin-pack/?do=download")
        self.assertRedirects(r, f"/files/file/{self.entry.pk}/download/{self.item.pk}/",
                             fetch_redirect_response=False)

    def test_hidden_category(self):
        hidden = File.objects.create(category=self.secret, title="Secret")
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(hidden.get_absolute_url()).status_code, 404)

    def test_submit_with_screenshot(self):
        self.client.force_login(self.bob)
        r = self.client.post(f"/files/category/{self.cat.pk}/submit/", {
            "title": "Maps", "version": "2.0", "description": "<p>New maps</p>",
            "upload": SimpleUploadedFile("maps.zip", b"PK..."), "screenshot": png_upload(),
        })
        entry = File.objects.get(title="Maps")
        self.assertRedirects(r, entry.get_absolute_url())
        kinds = sorted(entry.items.values_list("kind", flat=True))
        self.assertEqual(kinds, [Item.SCREENSHOT, Item.UPLOAD])
        self.assertTrue(entry.screenshot.thumbnail)
        self.assertContains(self.client.get(f"/files/category/{self.cat.pk}/"), "Maps")

    def test_guest_cannot_submit(self):
        r = self.client.get(f"/files/category/{self.cat.pk}/submit/")
        self.assertEqual(r.status_code, 302)

    def test_comment_and_moderate(self):
        self.client.force_login(self.bob)
        self.client.post(self.entry.get_absolute_url(), {"content": "<p>Great</p>"})
        comment = Comment.objects.get()
        self.assertEqual(comment.author, self.bob)
        self.client.force_login(self.mod)
        self.client.post(f"/files/comment/{comment.pk}/moderate/", {"action": "hide"})
        comment.refresh_from_db()
        self.assertTrue(comment.is_hidden)

    def test_delete_own_file(self):
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(f"/files/file/{self.entry.pk}/delete/").status_code, 403)
        self.client.force_login(self.alice)
        self.client.post(f"/files/file/{self.entry.pk}/delete/")
        self.assertFalse(File.objects.filter(pk=self.entry.pk).exists())
