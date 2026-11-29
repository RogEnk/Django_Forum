import io
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from apps.accounts.models import MemberGroup, User
from apps.forums.models import Attachment, Forum, ForumPermission, Post, Topic
from apps.pages import site_settings
from apps.pages.models import SiteSettings


def picture(name="photo.jpg", size=(40, 30), fmt="JPEG", exif=False):
    buffer = io.BytesIO()
    img = Image.new("RGB", size, "red")
    options = {}
    if exif:
        data = Image.Exif()
        data[0x010F] = "SecretCam"  # Make
        options["exif"] = data
    img.save(buffer, fmt, **options)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type=f"image/{fmt.lower()}")


class AttachmentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.members = MemberGroup.objects.create(name="Members")
        cls.readers = MemberGroup.objects.create(name="Readers")
        cls.forum = Forum.objects.create(name="Chat")
        ForumPermission.objects.create(forum=cls.forum, group=cls.members, can_start_topics=True,
                                       can_reply=True, can_upload=True)
        ForumPermission.objects.create(forum=cls.forum, group=cls.readers, can_download=False)
        cls.alice = User.objects.create_user("alice", "a@example.com", "x", primary_group=cls.members)
        cls.bob = User.objects.create_user("bob", "b@example.com", "x", primary_group=cls.members)
        cls.reader = User.objects.create_user("reader", "r@example.com", "x", primary_group=cls.readers)
        cls.topic = Topic.objects.create(forum=cls.forum, title="Hello", author=cls.alice)
        Post.objects.create(topic=cls.topic, author=cls.alice, content="<p>Hi</p>", is_first_post=True)

    def setUp(self):
        self.media = tempfile.mkdtemp()
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, self.media, True)
        site_settings.clear_cache()
        self.addCleanup(site_settings.clear_cache)

    def upload(self, file, user=None, forum=None):
        self.client.force_login(user or self.alice)
        return self.client.post(f"/forum/{(forum or self.forum).pk}/upload/", {"file": file})

    def test_picture_upload_is_stored_under_a_random_name_without_its_details(self):
        response = self.upload(picture(exif=True))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["is_image"])
        attachment = Attachment.objects.get()
        self.assertEqual(attachment.original_name, "photo.jpg")
        self.assertIsNone(attachment.post)
        self.assertTrue(attachment.file.name.startswith("attachments/images/"))
        self.assertNotIn("photo", attachment.file.name)
        self.assertEqual(data["url"], attachment.file.url)
        with Image.open(Path(self.media) / attachment.file.name) as img:
            self.assertNotIn(0x010F, img.getexif())

    def test_big_pictures_are_shrunk(self):
        SiteSettings.objects.create(pk=1, attachment_image_max_px=100)
        self.upload(picture(size=(400, 200)))
        with Image.open(Path(self.media) / Attachment.objects.get().file.name) as img:
            self.assertEqual(img.size, (100, 50))

    def test_reply_links_the_uploads_it_shows(self):
        image = self.upload(picture()).json()
        pdf = self.upload(SimpleUploadedFile("notes.pdf", b"%PDF-1.4 hello")).json()
        unused = self.upload(SimpleUploadedFile("other.txt", b"spare")).json()
        self.assertEqual(pdf["url"], f"/attachment/{pdf['id']}/")
        content = f'<p><img src="{image["url"]}"><a href="{pdf["url"]}">notes.pdf</a></p>'
        self.client.post(f"/topic/{self.topic.pk}/reply/", {"content": content})
        post = Post.objects.latest("pk")
        self.assertIn(image["url"], post.content)
        self.assertEqual({a.pk for a in post.attachments.all()}, {image["id"], pdf["id"]})
        self.assertIsNone(Attachment.objects.get(pk=unused["id"]).post)

    def test_someone_elses_upload_is_not_taken_into_a_post(self):
        image = self.upload(picture(), user=self.bob).json()
        self.client.force_login(self.alice)
        self.client.post(f"/topic/{self.topic.pk}/reply/", {"content": f'<p><img src="{image["url"]}"></p>'})
        self.assertIsNone(Attachment.objects.get().post)

    def test_imported_attachments_without_a_post_dont_count_as_waiting(self):
        # IPB attachments from messages and other places import with no post.
        Attachment.objects.bulk_create([
            Attachment(uploader=self.alice, ipb_id=n, file=f"ipb/monthly/x{n}.jpg", original_name="x.jpg")
            for n in range(1, 61)
        ])
        response = self.upload(picture())
        self.assertEqual(response.status_code, 200, response.content)
        image = response.json()
        self.client.post(f"/topic/{self.topic.pk}/reply/", {"content": f'<p><img src="{image["url"]}"></p>'})
        self.assertEqual(Attachment.objects.filter(ipb_id__isnull=False, post__isnull=False).count(), 0)

    def test_too_many_waiting_uploads_are_refused(self):
        Attachment.objects.bulk_create([
            Attachment(uploader=self.alice, file=f"attachments/images/x{n}.jpg", original_name="x.jpg")
            for n in range(50)
        ])
        response = self.upload(picture())
        self.assertEqual(response.status_code, 400)
        self.assertIn("uploads waiting", response.json()["error"])

    def test_upload_needs_the_upload_permission(self):
        response = self.upload(picture(), user=self.reader)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Attachment.objects.exists())

    def test_refuses_types_not_allowed_and_web_pages_always(self):
        SiteSettings.objects.create(pk=1, attachment_file_types="jpg pdf html svg")
        for name in ("page.html", "logo.svg", "run.php", "noextension", "data.zip"):
            response = self.upload(SimpleUploadedFile(name, b"<script>alert(1)</script>"))
            self.assertEqual(response.status_code, 400, name)
            self.assertIn("can't be attached", response.json()["error"])
        self.assertFalse(Attachment.objects.exists())

    def test_refuses_fake_pictures_and_big_files(self):
        response = self.upload(SimpleUploadedFile("evil.jpg", b"<html>not a picture</html>"))
        self.assertEqual(response.status_code, 400)
        response = self.upload(picture(name="real-png.jpg", fmt="PNG"))
        self.assertEqual(response.status_code, 400)
        SiteSettings.objects.create(pk=1, attachment_max_mb=1)
        site_settings.clear_cache()
        response = self.upload(SimpleUploadedFile("big.zip", b"x" * (1024 * 1024 + 1)))
        self.assertEqual(response.status_code, 400)
        self.assertIn("too big", response.json()["error"])
        self.assertFalse(Attachment.objects.exists())

    def test_file_download_checks_the_forum_permission(self):
        pdf = self.upload(SimpleUploadedFile("notes.pdf", b"%PDF-1.4 hello")).json()
        # Before it's posted, only the uploader can open it.
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(pdf["url"]).status_code, 404)
        self.client.force_login(self.alice)
        self.client.post(f"/topic/{self.topic.pk}/reply/", {"content": f'<p><a href="{pdf["url"]}">n</a></p>'})
        self.client.force_login(self.bob)
        response = self.client.get(pdf["url"])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.4 hello")
        self.assertIn('attachment; filename="notes.pdf"', response["Content-Disposition"])
        self.assertEqual(Attachment.objects.get().download_count, 1)
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(pdf["url"]).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(pdf["url"]).status_code, 404)

    def test_editor_gets_upload_settings_only_where_allowed(self):
        self.client.force_login(self.alice)
        page = self.client.get(self.topic.get_absolute_url())
        self.assertContains(page, f'data-upload-url="/forum/{self.forum.pk}/upload/"')
        self.client.force_login(self.reader)
        ForumPermission.objects.filter(group=self.readers).update(can_reply=True)
        page = self.client.get(self.topic.get_absolute_url())
        self.assertNotContains(page, "data-upload-url")

    def test_unused_uploads_are_removed_with_their_files(self):
        old = self.upload(picture()).json()
        Attachment.objects.filter(pk=old["id"]).update(uploaded_at=timezone.now() - timedelta(days=2))
        path = Path(self.media) / Attachment.objects.get(pk=old["id"]).file.name
        self.assertTrue(path.exists())
        self.upload(picture(name="new.jpg"))
        self.assertFalse(Attachment.objects.filter(pk=old["id"]).exists())
        self.assertFalse(path.exists())

    def test_deleting_a_post_deletes_its_files(self):
        pdf = self.upload(SimpleUploadedFile("notes.pdf", b"%PDF")).json()
        self.client.post(f"/topic/{self.topic.pk}/reply/", {"content": f'<p><a href="{pdf["url"]}">n</a></p>'})
        path = Path(self.media) / Attachment.objects.get().file.name
        Post.objects.latest("pk").delete()
        self.assertFalse(Attachment.objects.exists())
        self.assertFalse(path.exists())
