import shutil
import tempfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from apps.accounts.models import MemberGroup, User
from apps.addons.models import Addon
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
        cls.members = members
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

    # Approval queue -----------------------------------------------------------

    def _submit(self, user, category=None):
        self.client.force_login(user)
        self.client.post(f"/files/category/{(category or self.cat).pk}/submit/", {
            "title": "Maps", "upload": SimpleUploadedFile("maps.zip", b"PK..."),
        })
        return File.objects.get(title="Maps")

    def test_member_uploads_wait_for_approval(self):
        entry = self._submit(self.bob)
        self.assertFalse(entry.is_approved)
        self.assertTrue(entry.items.get().upload.name.startswith("downloads/files/"))
        # The member who added it sees it, marked as waiting.
        self.assertContains(self.client.get(entry.get_absolute_url()), "waiting for a moderator")
        # Other members and guests don't.
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(entry.get_absolute_url()).status_code, 404)
        self.assertNotContains(self.client.get(f"/files/category/{self.cat.pk}/"), "Maps")
        self.assertEqual(self.client.get("/files/approval-queue/").status_code, 403)
        self.assertEqual(self.client.post(f"/files/file/{entry.pk}/moderate/", {"action": "approve"}).status_code,
                         403)
        # A moderator finds it in the queue and approves it.
        self.client.force_login(self.mod)
        self.assertContains(self.client.get("/files/"), "1 file waiting for approval")
        self.assertContains(self.client.get("/files/approval-queue/"), "Maps")
        r = self.client.post(f"/files/file/{entry.pk}/moderate/", {"action": "approve", "next": "queue"})
        self.assertRedirects(r, "/files/approval-queue/", fetch_redirect_response=False)
        self.client.force_login(self.alice)
        self.assertContains(self.client.get(f"/files/category/{self.cat.pk}/"), "Maps")

    def test_reject_deletes(self):
        entry = self._submit(self.bob)
        self.client.force_login(self.mod)
        self.client.post(f"/files/file/{entry.pk}/moderate/", {"action": "reject"})
        self.assertFalse(File.objects.filter(pk=entry.pk).exists())

    def test_no_approval_needed(self):
        Category.objects.filter(pk=self.cat.pk).update(approve_submissions=False)
        self.assertTrue(self._submit(self.bob).is_approved)

    def test_moderators_skip_the_queue(self):
        CategoryPermission.objects.filter(category=self.cat, group__name="Mods").update(can_submit=True)
        self.assertTrue(self._submit(self.mod).is_approved)

    # Sending files ------------------------------------------------------------

    def _upload_item(self, name="downloads/files/2026/11/maps.zip", body=b"PK-maps"):
        path = Path(MEDIA) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        return Item.objects.create(file=self.entry, kind=Item.UPLOAD, upload=name, name="Maps.zip")

    def test_forum_sends_the_file(self):
        item = self._upload_item()
        r = self.client.get(f"/files/file/{self.entry.pk}/download/{item.pk}/")
        self.assertEqual(r.status_code, 302)  # guests can't download here
        self.client.force_login(self.bob)
        r = self.client.get(f"/files/file/{self.entry.pk}/download/{item.pk}/")
        self.assertEqual(b"".join(r.streaming_content), b"PK-maps")
        self.assertEqual(r["Content-Disposition"], 'attachment; filename="Maps.zip"')
        self.assertEqual(r["Content-Type"], "application/zip")

    def test_missing_file(self):
        item = Item.objects.create(file=self.entry, kind=Item.UPLOAD, upload="downloads/files/gone.zip")
        self.client.force_login(self.bob)
        with self.assertLogs("apps.downloads.sending", "WARNING"):
            r = self.client.get(f"/files/file/{self.entry.pk}/download/{item.pk}/")
        self.assertEqual(r.status_code, 404)

    def test_paths_cannot_escape(self):
        item = Item.objects.create(file=self.entry, kind=Item.UPLOAD, upload="../settings.py")
        self.client.force_login(self.bob)
        with self.assertLogs("apps.downloads.sending", "WARNING"):
            r = self.client.get(f"/files/file/{self.entry.pk}/download/{item.pk}/")
        self.assertEqual(r.status_code, 404)

    def test_files_left_in_ipb_folder(self):
        ipb = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, ipb, ignore_errors=True)
        (ipb / "monthly_2020_02").mkdir()
        (ipb / "monthly_2020_02" / "skins.zip.abc").write_bytes(b"PK-ipb")
        Addon.objects.update_or_create(key=Addon.DOWNLOADS, defaults={
            "file_mode": Addon.IN_PLACE, "ipb_folder": "/srv/ipb/downloads"})
        item = Item.objects.create(file=self.entry, kind=Item.UPLOAD, name="skins.zip",
                                   upload="ipb-downloads/monthly_2020_02/skins.zip.abc")
        self.client.force_login(self.bob)
        url = f"/files/file/{self.entry.pk}/download/{item.pk}/"
        with self.settings(IPB_DOWNLOADS_DIR=str(ipb)):
            r = self.client.get(url)
        self.assertEqual(b"".join(r.streaming_content), b"PK-ipb")
        self.assertEqual(r["Content-Type"], "application/zip")
        Addon.objects.filter(key=Addon.DOWNLOADS).update(send_mode=Addon.SEND_X_SENDFILE)
        r = self.client.get(url)
        self.assertEqual(r["X-Sendfile"], "/srv/ipb/downloads/monthly_2020_02/skins.zip.abc")
        self.assertEqual(r.content, b"")
        Addon.objects.filter(key=Addon.DOWNLOADS).update(send_mode=Addon.SEND_X_ACCEL)
        r = self.client.get(url)
        self.assertEqual(r["X-Accel-Redirect"], "/protected-files/ipb/monthly_2020_02/skins.zip.abc")

    def test_x_sendfile_for_new_uploads(self):
        item = self._upload_item()
        self.client.force_login(self.bob)
        Addon.objects.update_or_create(key=Addon.DOWNLOADS, defaults={
            "send_mode": Addon.SEND_X_SENDFILE, "server_media_root": "/srv/forum/media/"})
        r = self.client.get(f"/files/file/{self.entry.pk}/download/{item.pk}/")
        self.assertEqual(r["X-Sendfile"], "/srv/forum/media/downloads/files/2026/11/maps.zip")
        self.assertIn("attachment", r["Content-Disposition"])

    def test_redirect_mode(self):
        item = self._upload_item()
        self.client.force_login(self.bob)
        Addon.objects.update_or_create(key=Addon.DOWNLOADS, defaults={"send_mode": Addon.SEND_REDIRECT})
        r = self.client.get(f"/files/file/{self.entry.pk}/download/{item.pk}/")
        self.assertRedirects(r, "/media/downloads/files/2026/11/maps.zip", fetch_redirect_response=False)

    # Admin --------------------------------------------------------------------

    def test_set_group_permissions_on_many_categories(self):
        sub = Category.objects.create(name="Sub", parent=self.secret)
        self.client.force_login(User.objects.create_superuser("root", "r@x.com", "x"))
        url = "/admin/downloads/category/"
        r = self.client.post(url, {"action": "set_group_permissions", "_selected_action": [self.secret.pk]})
        self.assertContains(r, "Set a group&#x27;s permissions")
        r = self.client.post(url, {"action": "set_group_permissions", "_selected_action": [self.secret.pk],
                                   "apply": "1", "group": self.members.pk, "can_view": "on",
                                   "can_download": "on", "subcategories": "on"})
        self.assertEqual(r.status_code, 302)
        for category in (self.secret, sub):
            perm = CategoryPermission.objects.get(category=category, group=self.members)
            self.assertEqual((perm.can_view, perm.can_download, perm.can_submit), (True, True, False))

    def test_delivery_check(self):
        url = "/files/delivery-check/?mode=x-sendfile"
        self.client.force_login(self.mod)
        self.assertEqual(self.client.get(url + "&step=prepare").status_code, 403)  # staff only
        self.client.force_login(User.objects.create_superuser("root", "r@x.com", "x"))
        token = self.client.get(url + "&step=prepare").json()["token"]
        self.assertEqual((Path(MEDIA) / "downloads/files/delivery-check.txt").read_text(), token)
        self.assertTrue(self.client.get(url)["X-Sendfile"].endswith("/downloads/files/delivery-check.txt"))
        r = self.client.get("/files/delivery-check/?mode=django")
        self.assertEqual(b"".join(r.streaming_content), token.encode())
