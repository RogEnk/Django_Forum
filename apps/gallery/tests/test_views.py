import io
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image as PILImage

from apps.accounts.models import MemberGroup, User
from apps.gallery.models import Album, Category, CategoryPermission, Comment, Image

MEDIA = tempfile.mkdtemp()


def png_upload(name="pic.png", size=(800, 600)):
    buffer = io.BytesIO()
    PILImage.new("RGB", size, "red").save(buffer, "PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


@override_settings(MEDIA_ROOT=MEDIA)
class GalleryViewTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        guests = MemberGroup.objects.create(name="Guests", is_guest_group=True)
        members = MemberGroup.objects.create(name="Members")
        mods = MemberGroup.objects.create(name="Mods", is_moderator=True)
        cls.cat = Category.objects.create(name="Screenshots")
        CategoryPermission.objects.create(category=cls.cat, group=guests)
        CategoryPermission.objects.create(category=cls.cat, group=members, can_upload=True, can_comment=True)
        CategoryPermission.objects.create(category=cls.cat, group=mods, can_comment=True)
        cls.alice = User.objects.create_user("alice", "a@x.com", "x", primary_group=members)
        cls.bob = User.objects.create_user("bob", "b@x.com", "x", primary_group=members)
        cls.mod = User.objects.create_user("mod", "m@x.com", "x", primary_group=mods)

    def upload(self, user=None, **extra):
        self.client.force_login(user or self.alice)
        data = {"title": "Red square", "description": "<p>ok</p><script>x()</script>", "image": png_upload()}
        data.update(extra)
        return self.client.post(f"/gallery/category/{self.cat.pk}/upload/", data)

    def test_upload_makes_thumbnail_and_sanitises(self):
        response = self.upload()
        image = Image.objects.get()
        self.assertRedirects(response, image.get_absolute_url())
        self.assertEqual(image.description, "<p>ok</p>")
        with PILImage.open(image.thumbnail.path) as thumb:
            self.assertLessEqual(max(thumb.size), 480)
        page = self.client.get(image.get_absolute_url())
        self.assertContains(page, "Red square")
        self.assertContains(page, "image-placeholder.svg")  # fallback wired up

    def test_image_page_wires_up_full_screen_viewer(self):
        self.upload(title="First")
        self.upload(title="Second")
        first, second = Image.objects.order_by("pk")
        page = self.client.get(second.get_absolute_url()).content.decode()
        self.assertIn("data-viewer", page)
        self.assertIn(f'data-older="{first.get_absolute_url()}"', page)
        self.assertNotIn("data-newer=", page)
        self.assertIn("js/gallery.js", page)

    def test_rejects_non_images(self):
        self.client.force_login(self.alice)
        bad = SimpleUploadedFile("x.png", b"not an image", content_type="image/png")
        response = self.client.post(f"/gallery/category/{self.cat.pk}/upload/", {"title": "x", "image": bad})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Image.objects.exists())

    def test_guest_can_view_but_not_upload(self):
        self.upload()
        self.client.logout()
        self.assertContains(self.client.get("/gallery/"), "Screenshots")
        self.assertEqual(self.client.get(f"/gallery/category/{self.cat.pk}/upload/").status_code, 302)

    def test_private_album(self):
        album = Album.objects.create(category=self.cat, owner=self.alice, name="Mine", visibility=Album.PRIVATE)
        self.upload(album=album.pk)
        image = Image.objects.get()
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(album.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.get(image.get_absolute_url()).status_code, 404)
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(image.get_absolute_url()).status_code, 200)

    def test_cannot_upload_into_someone_elses_album(self):
        album = Album.objects.create(category=self.cat, owner=self.alice, name="Mine")
        response = self.upload(user=self.bob, album=album.pk)
        self.assertEqual(response.status_code, 200)  # form error: not a valid choice
        self.assertFalse(Image.objects.exists())

    def test_comments_and_moderation(self):
        self.upload()
        image = Image.objects.get()
        self.client.force_login(self.bob)
        self.client.post(image.get_absolute_url(), {"content": "<p>Nice</p>"})
        comment = Comment.objects.get()
        self.assertEqual(comment.author, self.bob)
        self.client.force_login(self.mod)
        self.client.post(f"/gallery/comment/{comment.pk}/moderate/", {"action": "hide"})
        self.client.logout()
        self.assertNotContains(self.client.get(image.get_absolute_url()), "Nice")

    def test_only_owner_or_moderator_deletes(self):
        self.upload()
        image = Image.objects.get()
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(f"/gallery/image/{image.pk}/delete/").status_code, 403)
        self.client.force_login(self.mod)
        self.client.post(f"/gallery/image/{image.pk}/delete/")
        self.assertFalse(Image.objects.exists())

    def test_missing_avatar_shows_placeholder(self):
        self.alice.avatar = "ipb/monthly_2020_01/gone.png"
        self.alice.save()
        response = self.client.get(self.alice.get_absolute_url())
        self.assertContains(response, "/media/ipb/monthly_2020_01/gone.png")
        self.assertContains(response, "avatar-placeholder.svg")
